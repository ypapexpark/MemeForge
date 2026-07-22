(() => {
  const TOKEN_KEY = "memeforge_token";
  const PREFS_KEY = "memeforge_prefs_v1";
  const $ = (id) => document.getElementById(id);

  let pollTimer = null;
  let activeJobId = null;

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }
  function setToken(t) {
    localStorage.setItem(TOKEN_KEY, t);
  }

  function loadPrefs() {
    try {
      return JSON.parse(localStorage.getItem(PREFS_KEY) || "{}") || {};
    } catch {
      return {};
    }
  }

  function confirmIfNeeded(message) {
    const prefs = loadPrefs();
    if (!prefs.confirmStart) return true;
    return window.confirm(message || "이 작업을 시작할까요?");
  }

  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    const token = getToken();
    // Open-free mode: no token needed. Token mode: send if stored.
    if (token) headers.set("X-Access-Token", token);
    if (options.json) {
      headers.set("Content-Type", "application/json");
      options.body = JSON.stringify(options.json);
      delete options.json;
    }
    const res = await fetch(path, { ...options, headers });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text };
    }
    if (!res.ok) {
      const detail = data?.detail || res.statusText;
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
  }

  async function uploadFile(file) {
    const fd = new FormData();
    fd.append("file", file);
    return api("/api/upload", { method: "POST", body: fd });
  }

  function setProgress(p, msg, detail) {
    $("progressBar").style.width = `${Math.round((p || 0) * 100)}%`;
    $("jobMsg").textContent = msg || "";
    if (detail !== undefined) {
      const el = $("jobDetail");
      if (detail) {
        el.hidden = false;
        el.textContent = typeof detail === "string" ? detail : JSON.stringify(detail, null, 2);
      }
    }
  }

  function setCancelVisible(show) {
    $("cancelJobBtn").hidden = !show;
  }

  function clearResultMedia() {
    const video = $("resultVideo");
    const img = $("resultImage");
    video.hidden = true;
    img.hidden = true;
    video.removeAttribute("src");
    img.removeAttribute("src");
    $("emptyState").hidden = false;
    $("downloadLink").hidden = true;
  }

  function showResult(job) {
    const url = job?.result?.output_url;
    if (!url) {
      clearResultMedia();
      return;
    }
    fetchBlob(url)
      .then((blobUrl) => {
        const video = $("resultVideo");
        const img = $("resultImage");
        const link = $("downloadLink");
        const isImg = /\.(png|jpg|jpeg|webp)$/i.test(job.result.output_file || "");
        $("emptyState").hidden = true;
        if (isImg) {
          video.hidden = true;
          video.removeAttribute("src");
          img.hidden = false;
          img.src = blobUrl;
        } else {
          img.hidden = true;
          img.removeAttribute("src");
          video.hidden = false;
          video.src = blobUrl;
        }
        link.href = blobUrl;
        link.download = job.result.output_file || "output";
        link.hidden = false;
      })
      .catch((e) => {
        $("jobMsg").textContent = `결과 불러오기 실패: ${e.message}`;
        $("jobMsg").className = "msg bad";
      });
  }

  async function fetchBlob(url) {
    const res = await fetch(url, { headers: { "X-Access-Token": getToken() } });
    if (!res.ok) throw new Error("파일을 가져오지 못했습니다");
    return URL.createObjectURL(await res.blob());
  }

  async function pollJob(id) {
    $("jobId").textContent = id ? `작업 ${id.slice(0, 8)}…` : "";
    activeJobId = id;
    setCancelVisible(true);
    if (pollTimer) clearInterval(pollTimer);

    const tick = async () => {
      try {
        const job = await api(`/api/jobs/${id}`);
        setProgress(job.progress, job.message || job.status, job.error || null);
        const terminal = ["succeeded", "failed", "cancelled"].includes(job.status);
        $("jobMsg").className =
          "msg" +
          (job.status === "failed" || job.status === "cancelled"
            ? " bad"
            : job.status === "succeeded"
              ? " ok"
              : "");
        if (terminal) {
          clearInterval(pollTimer);
          pollTimer = null;
          setCancelVisible(false);
          if (job.status === "succeeded") {
            showResult(job);
            const r = job.result || {};
            const qbits = [];
            if (r.output_label) qbits.push(r.output_label);
            if (r.output_resolution) qbits.push(r.output_resolution);
            if (r.encode?.crf != null) qbits.push(`CRF ${r.encode.crf}`);
            if (qbits.length) {
              $("jobMsg").textContent = `완료 · ${qbits.join(" · ")}`;
            }
          }
          if (job.status === "failed") setProgress(1, "실패했습니다", job.error);
          refreshJobs();
        }
      } catch (e) {
        setProgress(0, e.message);
        $("jobMsg").className = "msg bad";
      }
    };
    await tick();
    pollTimer = setInterval(tick, 1200);
  }

  async function refreshJobs() {
    try {
      const list = await api("/api/jobs?limit=8");
      const el = $("jobList");
      el.innerHTML = "";
      if (!list.length) {
        el.innerHTML = '<p class="msg">아직 없습니다</p>';
        return;
      }
      for (const j of list) {
        const div = document.createElement("div");
        div.className = "job-item";
        const label =
          j.job_type === "face_swap"
            ? "얼굴 바꾸기"
            : j.job_type === "compose"
              ? "사진 합성"
              : j.job_type === "image_gen"
                ? "이미지 만들기"
                : j.job_type;
        const st =
          j.status === "succeeded"
            ? "ok"
            : j.status === "failed" || j.status === "cancelled"
              ? "bad"
              : j.status === "running" || j.status === "queued"
                ? "run"
                : "";
        const statusKo =
          j.status === "succeeded"
            ? "완료"
            : j.status === "failed"
              ? "실패"
              : j.status === "cancelled"
                ? "취소"
                : j.status === "running"
                  ? "진행 중"
                  : j.status === "queued"
                    ? "대기"
                    : j.status;
        div.innerHTML = `<div class="t">${label}</div><div class="s ${st}">${statusKo} · ${Math.round(
          (j.progress || 0) * 100
        )}%</div>`;
        div.onclick = () => pollJob(j.id);
        el.appendChild(div);
      }
    } catch {
      /* locked */
    }
  }

  function setMode(mode) {
    document.querySelectorAll(".mode").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });
    document.querySelectorAll(".flow").forEach((f) => {
      if (f.id === "flow-pipeline") return; // advanced stays
      f.classList.toggle("active", f.id === `flow-${mode}`);
    });
  }

  function applyReady(h, accessMode) {
    $("studio").hidden = false;
    $("authPanel").hidden = true;
    const eng = h.face_engine_active || "ok";
    if (accessMode === "open_free") {
      $("statusPill").textContent = eng === "insightface" ? "무료 공개 · 고품질" : "무료 공개";
    } else {
      $("statusPill").textContent = eng === "insightface" ? "준비됨 · 고품질" : "준비됨";
    }
    $("statusPill").className = "pill ok";
    $("demoComposeBtn").disabled = false;
    refreshJobs();
  }

  async function openFreeEnter() {
    // No token: hit health without Authorization
    const h = await fetch("/api/health").then(async (r) => {
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.detail || r.statusText);
      return data;
    });
    applyReady(h, "open_free");
    return true;
  }

  async function unlockWithToken(t) {
    if (!t) {
      $("authStatus").textContent = "토큰을 입력하세요";
      $("authStatus").className = "msg bad";
      return false;
    }
    setToken(t);
    $("tokenInput").value = t;
    try {
      const h = await api("/api/health");
      applyReady(h, "token");
      return true;
    } catch (e) {
      $("authPanel").hidden = false;
      $("studio").hidden = true;
      $("authStatus").textContent = e.message;
      $("authStatus").className = "msg bad";
      $("statusPill").textContent = "잠김";
      $("statusPill").className = "pill bad";
      return false;
    }
  }

  async function tryLocalBootstrap() {
    try {
      const pub = await fetch("/api/config/public").then((r) => r.json());
      if (pub.is_open_free || pub.access_mode === "open_free" || pub.needs_token === false) {
        return openFreeEnter();
      }
      if (!pub.local_bootstrap_available) {
        $("authPanel").hidden = false;
        $("authHelp").textContent = "토큰을 붙여넣고 시작하세요.";
        return false;
      }
      const boot = await fetch("/api/local/bootstrap").then(async (r) => {
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.detail || r.statusText);
        return data;
      });
      return unlockWithToken(boot.token);
    } catch {
      $("authPanel").hidden = false;
      return false;
    }
  }

  // Mode cards
  document.querySelectorAll(".mode").forEach((btn) => {
    btn.addEventListener("click", () => setMode(btn.dataset.mode));
  });

  $("cScale")?.addEventListener("input", (e) => {
    $("scaleVal").textContent = e.target.value;
  });

  /** Fallback if /api/config/public is unavailable */
  const PLATFORM_FALLBACK = [
    {
      id: "instagram",
      title: "Instagram",
      subtitle: "릴스 · 스토리 · 피드 세로",
      badge: "세로 추천",
      res_label: "1080×1920 (Full HD 세로)",
      bullets: [
        "해상도: 1080×1920 (9:16 세로)",
        "맞춤: 화면 꽉 채움 · 가운데 크롭",
        "프레임: 최대 30fps",
        "인코딩: H.264 · CRF 18 · 오디오 192kbps",
        "용도: 릴스, 스토리, 세로 피드",
      ],
      hint:
        "<strong>Instagram</strong> — <strong>1080×1920 (9:16)</strong> 릴스·스토리 규격. 가운데 크롭 · Full HD 세로.",
    },
    {
      id: "tiktok",
      title: "TikTok",
      subtitle: "틱톡 세로 영상",
      badge: null,
      res_label: "1080×1920 (Full HD 세로)",
      bullets: [
        "해상도: 1080×1920 (9:16 세로)",
        "맞춤: 풀스크린 가운데 크롭",
        "프레임: 최대 30fps",
        "인코딩: H.264 · CRF 19 · 오디오 192kbps",
        "용도: 틱톡 업로드",
      ],
      hint: "<strong>TikTok</strong> — <strong>1080×1920 (9:16)</strong> 세로 풀스크린 규격.",
    },
    {
      id: "youtube_shorts",
      title: "YouTube Shorts",
      subtitle: "유튜브 쇼츠 세로",
      badge: null,
      res_label: "1080×1920 (Full HD 세로)",
      bullets: [
        "해상도: 1080×1920 (9:16 세로)",
        "맞춤: 가운데 크롭",
        "프레임: 최대 30fps",
        "인코딩: H.264 · CRF 17 · 오디오 192kbps",
        "용도: 유튜브 쇼츠",
      ],
      hint: "<strong>YouTube Shorts</strong> — <strong>1080×1920 (9:16)</strong> 쇼츠 세로 권장.",
    },
    {
      id: "youtube",
      title: "YouTube",
      subtitle: "일반 업로드 가로 1080p",
      badge: "가로",
      res_label: "1920×1080 (Full HD 가로)",
      bullets: [
        "해상도: 1920×1080 (16:9 가로)",
        "맞춤: 16:9 가운데 크롭",
        "프레임: 최대 30fps",
        "인코딩: H.264 · CRF 18 · 오디오 192kbps",
        "용도: 유튜브 일반(가로) 업로드",
      ],
      hint:
        "<strong>YouTube 일반</strong> — <strong>1920×1080 (16:9)</strong> 가로. 쇼츠는 Shorts를 고르세요.",
    },
  ];

  let platformPresets = PLATFORM_FALLBACK.slice();

  function renderPlatformGrid(gridId, radioName, hintId, defaultId) {
    const grid = $(gridId);
    const hint = $(hintId);
    if (!grid) return;

    grid.innerHTML = "";
    platformPresets.forEach((p, i) => {
      const checked = p.id === defaultId || (!defaultId && i === 0);
      const label = document.createElement("label");
      label.className = "q-card" + (checked ? " active" : "");
      label.innerHTML = `
        <input type="radio" name="${radioName}" value="${p.id}" ${checked ? "checked" : ""} />
        ${p.badge ? `<span class="q-badge">${p.badge}</span>` : ""}
        <span class="q-title">${p.title}</span>
        <span class="q-res">${p.subtitle || ""} · <strong>${p.res_label || ""}</strong></span>
        <ul class="q-list">${(p.bullets || []).map((b) => `<li>${b}</li>`).join("")}</ul>
      `;
      grid.appendChild(label);
    });

    const sync = () => {
      const q = getSelectedPlatform(radioName) || defaultId || "instagram";
      grid.querySelectorAll(".q-card").forEach((c) => {
        const input = c.querySelector(`input[name="${radioName}"]`);
        c.classList.toggle("active", !!(input && input.checked));
      });
      const preset = platformPresets.find((x) => x.id === q);
      if (hint && preset) hint.innerHTML = preset.hint || "";
    };

    grid.querySelectorAll(".q-card").forEach((c) => {
      c.addEventListener("click", () => {
        const input = c.querySelector(`input[name="${radioName}"]`);
        if (input) input.checked = true;
        sync();
      });
    });
    grid.querySelectorAll(`input[name="${radioName}"]`).forEach((r) => {
      r.addEventListener("change", sync);
    });
    sync();
  }

  function getSelectedPlatform(radioName) {
    const el = document.querySelector(`input[name="${radioName}"]:checked`);
    return el?.value || "instagram";
  }

  function getSelectedQuality() {
    return getSelectedPlatform("fsPlatform");
  }

  const SLOT_LABELS = [
    { title: "인물 1", pos: "화면 왼쪽" },
    { title: "인물 2", pos: "가운데 · 왼쪽에서 두 번째" },
    { title: "인물 3", pos: "오른쪽 · 왼쪽에서 세 번째" },
    { title: "인물 4", pos: "맨 오른쪽" },
  ];

  function getPersonCount() {
    const el = document.querySelector('input[name="fsPersonCount"]:checked');
    return Math.max(1, Math.min(4, parseInt(el?.value || "1", 10)));
  }

  function getSameFaceAll() {
    return !!$("fsSameFaceAll")?.checked;
  }

  function renderFaceSlots() {
    const n = getPersonCount();
    const sameAll = getSameFaceAll();
    const host = $("fsFaceSlots");
    const guide = $("fsPersonGuide");
    const slotGuide = $("fsSlotGuide");
    const status = $("fsFaceStatus");
    const sameStep = $("fsSameFaceStep");
    if (!host) return;

    // Show "same face for all" only when person count is 1 (toggle for multi is inverted UX)
    // When n>=2, default is multi-slot. Optional: still show unify checkbox on n>=2
    if (sameStep) {
      sameStep.hidden = n < 2;
    }

    const need = sameAll && n >= 2 ? 1 : n;
    if (guide) {
      if (need === 1 && n === 1) {
        guide.innerHTML =
          "<strong>1명</strong>이면 얼굴 사진 <strong>1장</strong>만 올리면 됩니다. 영상 전체(20초 등)를 한 번에 처리합니다.";
      } else if (sameAll) {
        guide.innerHTML =
          `인원 ${n}명이지만 <strong>같은 얼굴로 전원 통일</strong>합니다. 사진 <strong>1장</strong>만 올리세요.`;
      } else {
        guide.innerHTML =
          `동시에 최대 <strong>${n}명</strong>이 나오면 → 얼굴 사진 <strong>${n}장</strong>을 올려 주세요. ` +
          `순서: <strong>왼쪽 → 오른쪽</strong>. 초 단위로 영상을 자를 필요 없습니다.`;
      }
    }
    if (slotGuide) {
      slotGuide.innerHTML = sameAll
        ? "한 장 사진이 화면에 잡히는 <strong>모든 얼굴</strong>에 적용됩니다."
        : need === 1
          ? "주인공(가장 크게 보이는 얼굴)에 적용됩니다."
          : `사진 ${need}장 · 매 프레임 얼굴을 <strong>왼쪽→오른쪽</strong>으로 정렬해 인물 1·2·3…에 짝짓습니다.`;
    }

    // Preserve already selected files when re-rendering if count unchanged-ish
    const prevFiles = [];
    host.querySelectorAll('input[type="file"]').forEach((inp, i) => {
      prevFiles[i] = inp.files?.[0] || null;
    });

    host.innerHTML = "";
    const slotsToShow = need;
    for (let i = 0; i < slotsToShow; i++) {
      const meta = SLOT_LABELS[i] || { title: `인물 ${i + 1}`, pos: "" };
      const wrap = document.createElement("div");
      wrap.className = "face-slot";
      const inputId = `fsFace${i}`;
      wrap.innerHTML = `
        <div class="face-slot-head">
          <span class="face-slot-title">${sameAll ? "공통 얼굴 사진" : meta.title}</span>
          <span class="face-slot-pos">${sameAll ? "전원 동일" : meta.pos}</span>
        </div>
        <label class="drop" data-input="${inputId}">
          <input type="file" id="${inputId}" accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" />
          <span class="drop-title">${sameAll ? "얼굴 사진 1장" : `사진 ${i + 1}장째 올리기`}</span>
          <span class="file-name" data-for="${inputId}">아직 없음</span>
        </label>
      `;
      host.appendChild(wrap);
      const input = wrap.querySelector("input");
      if (prevFiles[i]) {
        const dt = new DataTransfer();
        dt.items.add(prevFiles[i]);
        input.files = dt.files;
        const nameEl = wrap.querySelector(".file-name");
        if (nameEl) nameEl.textContent = prevFiles[i].name;
      }
    }
    bindDrops(host);
    updateFaceSlotStatus();
  }

  function updateFaceSlotStatus() {
    const status = $("fsFaceStatus");
    if (!status) return;
    const n = getPersonCount();
    const sameAll = getSameFaceAll();
    const need = sameAll && n >= 2 ? 1 : n;
    let have = 0;
    for (let i = 0; i < need; i++) {
      if ($(`fsFace${i}`)?.files?.[0]) have += 1;
    }
    if (have >= need) {
      status.textContent = sameAll
        ? "준비 완료 · 사진 1장으로 전원 적용"
        : `준비 완료 · ${have}/${need}장`;
      status.className = "msg ok";
    } else {
      status.textContent = `사진 ${need}장 중 ${have}장 올렸습니다. ${need - have}장 더 올려 주세요.`;
      status.className = "msg";
    }
  }

  function bindDrops(root) {
    const scope = root || document;
    scope.querySelectorAll(".drop").forEach((zone) => {
      if (zone.dataset.bound === "1") return;
      zone.dataset.bound = "1";
      const inputId = zone.dataset.input;
      const input = $(inputId);
      if (!input) return;
      const nameEl = document.querySelector(`.file-name[data-for="${inputId}"]`);
      const updateName = () => {
        if (nameEl) nameEl.textContent = input.files?.[0]?.name || "아직 없음";
        updateFaceSlotStatus();
      };
      input.addEventListener("change", updateName);
      zone.addEventListener("dragover", (e) => {
        e.preventDefault();
        zone.classList.add("over");
      });
      zone.addEventListener("dragleave", () => zone.classList.remove("over"));
      zone.addEventListener("drop", (e) => {
        e.preventDefault();
        zone.classList.remove("over");
        const file = e.dataTransfer?.files?.[0];
        if (!file) return;
        const dt = new DataTransfer();
        dt.items.add(file);
        input.files = dt.files;
        updateName();
      });
    });
  }

  function setPersonCount(n) {
    n = Math.max(1, Math.min(4, parseInt(n, 10) || 1));
    document.querySelectorAll('input[name="fsPersonCount"]').forEach((r) => {
      r.checked = parseInt(r.value, 10) === n;
      r.closest(".pc-chip")?.classList.toggle("active", r.checked);
    });
    renderFaceSlots();
  }

  function bindPersonCountUI() {
    const syncChips = () => {
      document.querySelectorAll('input[name="fsPersonCount"]').forEach((r) => {
        r.closest(".pc-chip")?.classList.toggle("active", r.checked);
      });
      renderFaceSlots();
    };
    document.querySelectorAll('input[name="fsPersonCount"]').forEach((r) => {
      r.addEventListener("change", syncChips);
      r.closest(".pc-chip")?.addEventListener("click", () => {
        r.checked = true;
        syncChips();
      });
    });
    $("fsSameFaceAll")?.addEventListener("change", () => renderFaceSlots());
    syncChips();

    // Enable analyze when video chosen
    const vInput = $("fsVideo");
    const aBtn = $("fsAnalyzeBtn");
    if (vInput && aBtn) {
      const syncBtn = () => {
        aBtn.disabled = !vInput.files?.[0];
      };
      vInput.addEventListener("change", syncBtn);
      syncBtn();
    }

    $("fsAnalyzeBtn")?.addEventListener("click", () =>
      withBusy($("fsAnalyzeBtn"), async () => {
        const file = $("fsVideo")?.files?.[0];
        if (!file) throw new Error("먼저 영상을 올려 주세요");
        const st = $("fsAnalyzeStatus");
        if (st) {
          st.textContent = "영상 업로드 후 얼굴 수 분석 중… (수십 초 걸릴 수 있어요)";
          st.className = "msg";
        }
        setProgress(0.05, "영상 분석 중…");
        const up = await uploadFile(file);
        const result = await api("/api/analyze/video", {
          method: "POST",
          json: { video_file: up.file, max_samples: 24 },
        });
        const suggested = result.suggested_person_count || 1;
        setPersonCount(suggested);
        if (st) {
          st.innerHTML =
            (result.guide_html || `추천 인원 ${suggested}명`) +
            (result.max_concurrent_faces != null
              ? ` <span class="mono">(최대 동시 ${result.max_concurrent_faces}명 · 샘플 ${result.samples}장)</span>`
              : "");
          st.className = "msg ok";
        }
        const guide = $("fsPersonGuide");
        if (guide && result.guide_html) guide.innerHTML = result.guide_html;
        setProgress(1, `분석 완료 · 인원 ${suggested}명 추천`);
        $("jobMsg").className = "msg ok";
      })
    );
  }

  function collectFaceFiles() {
    const n = getPersonCount();
    const sameAll = getSameFaceAll();
    const need = sameAll && n >= 2 ? 1 : n;
    const files = [];
    for (let i = 0; i < need; i++) {
      const f = $(`fsFace${i}`)?.files?.[0];
      if (f) files.push(f);
    }
    return { files, need, personCount: n, sameAll };
  }

  function getComposePlatform() {
    return getSelectedPlatform("cPlatform");
  }

  function mountPlatformPickers() {
    const prefs = loadPrefs();
    const def = prefs.defaultPlatform || "instagram";
    renderPlatformGrid("fsPlatformGrid", "fsPlatform", "fsQualityHint", def);
    renderPlatformGrid("cPlatformGrid", "cPlatform", "cQualityHint", def);

    // Optional: expand advanced section by preference (one-shot open)
    if (prefs.showAdvancedOpen) {
      const adv = document.querySelector("details.advanced");
      if (adv) adv.open = true;
    }
  }

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const ta = $("pipeCommand");
      ta.value = (ta.value ? ta.value + " " : "") + chip.dataset.fill;
    });
  });

  $("saveTokenBtn").addEventListener("click", () => unlockWithToken($("tokenInput").value.trim()));
  $("tokenInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") unlockWithToken($("tokenInput").value.trim());
  });

  $("cancelJobBtn").addEventListener("click", async () => {
    if (!activeJobId) return;
    try {
      await api(`/api/jobs/${activeJobId}/cancel`, { method: "POST" });
      setProgress(1, "취소됨");
      $("jobMsg").className = "msg bad";
      setCancelVisible(false);
      refreshJobs();
    } catch (e) {
      $("jobMsg").textContent = e.message;
      $("jobMsg").className = "msg bad";
    }
  });

  async function withBusy(btn, fn) {
    btn.disabled = true;
    try {
      await fn();
    } catch (e) {
      setProgress(0, e.message);
      $("jobMsg").className = "msg bad";
      $("jobDetail").hidden = false;
      $("jobDetail").textContent = e.message;
    } finally {
      btn.disabled = false;
    }
  }

  $("demoComposeBtn").addEventListener("click", () =>
    withBusy($("demoComposeBtn"), async () => {
      if (!confirmIfNeeded("샘플 합성을 시작할까요?")) return;
      setMode("compose");
      setProgress(0.05, "샘플 준비 중…");
      clearResultMedia();
      const res = await api("/api/local/demo/compose", { method: "POST" });
      await pollJob(res.job.id);
    })
  );

  $("runFaceSwap").addEventListener("click", () =>
    withBusy($("runFaceSwap"), async () => {
      if (!$("fsVideo").files[0]) throw new Error("영상을 올려 주세요");
      const { files, need, personCount, sameAll } = collectFaceFiles();
      if (files.length < need) {
        throw new Error(
          personCount >= 2 && !sameAll
            ? `인물 ${personCount}명 → 얼굴 사진 ${need}장을 모두 올려 주세요. (지금 ${files.length}장)`
            : "얼굴 사진을 올려 주세요"
        );
      }
      if (!confirmIfNeeded("얼굴 바꾸기를 시작할까요?")) return;
      clearResultMedia();
      setProgress(0.02, "올리는 중…");
      const video_file = (await uploadFile($("fsVideo").files[0])).file;
      const face_files = [];
      for (const f of files) {
        face_files.push((await uploadFile(f)).file);
      }
      const quality = getSelectedQuality();
      let face_target_mode = "largest";
      if (sameAll && personCount >= 2) face_target_mode = "all";
      else if (face_files.length >= 2) face_target_mode = "slots";
      const job = await api("/api/jobs", {
        method: "POST",
        json: {
          job_type: "face_swap",
          video_file,
          face_file: face_files[0],
          face_files,
          quality,
          face_target_mode,
          person_count: personCount,
          max_faces: Math.max(6, personCount),
        },
      });
      await pollJob(job.id);
    })
  );

  $("runCompose").addEventListener("click", () =>
    withBusy($("runCompose"), async () => {
      if (!$("cVideo").files[0]) throw new Error("영상을 올려 주세요");
      if (!confirmIfNeeded("사진 합성을 시작할까요?")) return;
      clearResultMedia();
      setProgress(0.02, "올리는 중…");
      const video_file = (await uploadFile($("cVideo").files[0])).file;
      let image_file = null;
      if ($("cImage").files[0]) image_file = (await uploadFile($("cImage").files[0])).file;
      const job = await api("/api/jobs", {
        method: "POST",
        json: {
          job_type: "compose",
          video_file,
          image_file,
          subtitle: $("cSubtitle").value,
          position: $("cPosition").value,
          overlay_scale: parseFloat($("cScale").value),
          quality: getComposePlatform(),
        },
      });
      await pollJob(job.id);
    })
  );

  $("runImageGen").addEventListener("click", () =>
    withBusy($("runImageGen"), async () => {
      const prompt = $("igPrompt").value.trim();
      if (!prompt) throw new Error("설명을 입력해 주세요");
      if (!confirmIfNeeded("이미지 생성을 시작할까요?")) return;
      clearResultMedia();
      setProgress(0.05, "생성 중…");
      const job = await api("/api/jobs", {
        method: "POST",
        json: { job_type: "image_gen", prompt },
      });
      await pollJob(job.id);
    })
  );

  $("runPipeline").addEventListener("click", () =>
    withBusy($("runPipeline"), async () => {
      const command = $("pipeCommand").value.trim();
      if (!command) throw new Error("명령어를 입력해 주세요");
      if (!confirmIfNeeded("파이프라인을 실행할까요?")) return;
      clearResultMedia();
      setProgress(0.02, "올리는 중…");
      let video_file = null,
        face_file = null,
        image_file = null;
      if ($("pipeVideo").files[0]) video_file = (await uploadFile($("pipeVideo").files[0])).file;
      if ($("pipeFace").files[0]) face_file = (await uploadFile($("pipeFace").files[0])).file;
      if ($("pipeImage").files[0]) image_file = (await uploadFile($("pipeImage").files[0])).file;
      const job = await api("/api/jobs", {
        method: "POST",
        json: { job_type: "pipeline", command, video_file, face_file, image_file },
      });
      await pollJob(job.id);
    })
  );

  // Boot
  (async () => {
    clearResultMedia();
    setMode("identity");
    let pub = null;
    try {
      pub = await fetch("/api/config/public").then((r) => r.json());
      if (Array.isArray(pub.export_presets) && pub.export_presets.length) {
        platformPresets = pub.export_presets;
      }
      if (pub.platform_phase) {
        // optional badge if present later
      }
    } catch {
      /* use fallback */
    }
    mountPlatformPickers();
    bindDrops(document);
    bindPersonCountUI();

    // Free open service: no token, open studio immediately
    if (pub && (pub.is_open_free || pub.needs_token === false)) {
      try {
        await openFreeEnter();
        return;
      } catch (e) {
        $("authPanel").hidden = false;
        $("authHelp").textContent = "서버 연결에 실패했습니다. 잠시 후 다시 시도하세요.";
        $("authStatus").textContent = e.message || String(e);
        $("authStatus").className = "msg bad";
        return;
      }
    }

    const saved = getToken();
    if (saved) {
      const ok = await unlockWithToken(saved);
      if (ok) return;
    }
    await tryLocalBootstrap();
  })();
})();
