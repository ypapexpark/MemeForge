(() => {
  const TOKEN_KEY = "memeforge_token";

  const $ = (id) => document.getElementById(id);
  const tokenInput = $("tokenInput");
  const authStatus = $("authStatus");
  const studio = $("studio");
  const authPanel = $("authPanel");

  let pollTimer = null;

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }

  function setToken(t) {
    localStorage.setItem(TOKEN_KEY, t);
  }

  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    const token = getToken();
    if (token) headers.set("X-Access-Token", token);
    if (options.json) {
      headers.set("Content-Type", "application/json");
      options.body = JSON.stringify(options.json);
      delete options.json;
    }
    const res = await fetch(path, { ...options, headers });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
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
    if (detail) {
      $("jobDetail").hidden = false;
      $("jobDetail").textContent = typeof detail === "string" ? detail : JSON.stringify(detail, null, 2);
    }
  }

  function showResult(job) {
    const box = $("resultBox");
    const video = $("resultVideo");
    const img = $("resultImage");
    const link = $("downloadLink");
    const url = job?.result?.output_url;
    if (!url) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const authedUrl = url; // browser will need token — use blob fetch
    fetchBlob(url).then((blobUrl) => {
      const isImg = /\.(png|jpg|jpeg|webp)$/i.test(job.result.output_file || "");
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
    }).catch((e) => {
      $("jobMsg").textContent = `결과 로드 실패: ${e.message}`;
      $("jobMsg").className = "status bad";
    });
  }

  async function fetchBlob(url) {
    const res = await fetch(url, { headers: { "X-Access-Token": getToken() } });
    if (!res.ok) throw new Error("file fetch failed");
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  }

  let activeJobId = null;

  function setCancelVisible(show) {
    const btn = $("cancelJobBtn");
    if (btn) btn.hidden = !show;
  }

  async function pollJob(id) {
    $("jobId").textContent = id;
    activeJobId = id;
    setCancelVisible(true);
    if (pollTimer) clearInterval(pollTimer);

    const tick = async () => {
      try {
        const job = await api(`/api/jobs/${id}`);
        setProgress(job.progress, job.message || job.status, {
          status: job.status,
          cost: job.cost,
          result: job.result,
          error: job.error,
        });
        const terminal = ["succeeded", "failed", "cancelled"].includes(job.status);
        $("jobMsg").className =
          "status" +
          (job.status === "failed" || job.status === "cancelled"
            ? " bad"
            : job.status === "succeeded"
              ? " ok"
              : "");
        if (terminal) {
          clearInterval(pollTimer);
          pollTimer = null;
          setCancelVisible(false);
          if (job.status === "succeeded") showResult(job);
          refreshJobs();
        }
      } catch (e) {
        setProgress(0, e.message);
        $("jobMsg").className = "status bad";
      }
    };
    await tick();
    pollTimer = setInterval(tick, 1200);
  }

  $("cancelJobBtn").addEventListener("click", async () => {
    if (!activeJobId) return;
    try {
      await api(`/api/jobs/${activeJobId}/cancel`, { method: "POST" });
      setProgress(1, "취소 요청됨");
      $("jobMsg").className = "status bad";
      setCancelVisible(false);
      refreshJobs();
    } catch (e) {
      $("jobMsg").textContent = e.message;
      $("jobMsg").className = "status bad";
    }
  });

  async function refreshJobs() {
    try {
      const list = await api("/api/jobs?limit=12");
      const el = $("jobList");
      el.innerHTML = "";
      for (const j of list) {
        const div = document.createElement("div");
        div.className = "job-item";
        const st =
          j.status === "succeeded" ? "ok" :
          j.status === "failed" ? "bad" :
          j.status === "running" || j.status === "queued" ? "run" : "";
        div.innerHTML = `<div class="t">${j.job_type}</div><div class="s ${st}">${j.status} · ${(j.progress * 100).toFixed(0)}%</div>`;
        div.onclick = () => pollJob(j.id);
        el.appendChild(div);
      }
    } catch {
      /* ignore when locked */
    }
  }

  async function unlock() {
    const t = tokenInput.value.trim();
    if (!t) {
      authStatus.textContent = "토큰을 입력하세요.";
      authStatus.className = "status bad";
      return;
    }
    setToken(t);
    try {
      const h = await api("/api/health");
      authStatus.textContent = `해제됨 · mode=${h.mode} · face=${h.face_engine_active || "?"}`;
      authStatus.className = "status ok";
      studio.hidden = false;
      authPanel.querySelector("h2").textContent = "Access Token (저장됨)";
      $("modeBadge").textContent = h.mode;
      const ib = $("imgBadge");
      ib.textContent = h.image_gen_enabled ? "image gen ON" : "image gen placeholder";
      ib.className = "badge" + (h.image_gen_enabled ? " ok" : " muted");
      const eb = $("engineBadge");
      if (eb) {
        const eng = h.face_engine_active || "unknown";
        eb.textContent = `face · ${eng}`;
        eb.className = "badge" + (eng === "insightface" ? " ok" : " muted");
      }
      refreshJobs();
    } catch (e) {
      authStatus.textContent = e.message;
      authStatus.className = "status bad";
      studio.hidden = true;
    }
  }

  // Tabs
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $("tab-" + btn.dataset.tab).classList.add("active");
    });
  });

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const ta = $("pipeCommand");
      ta.value = (ta.value ? ta.value + " " : "") + chip.dataset.fill;
    });
  });

  $("cScale").addEventListener("input", (e) => {
    $("scaleVal").textContent = e.target.value;
  });

  $("saveTokenBtn").addEventListener("click", unlock);
  tokenInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") unlock();
  });

  async function withBusy(btn, fn) {
    btn.disabled = true;
    try { await fn(); }
    catch (e) {
      setProgress(0, e.message);
      $("jobMsg").className = "status bad";
      $("jobDetail").hidden = false;
      $("jobDetail").textContent = e.message;
    } finally {
      btn.disabled = false;
    }
  }

  $("runPipeline").addEventListener("click", () => withBusy($("runPipeline"), async () => {
    setProgress(0.02, "업로드 중…");
    let video_file = null, face_file = null, image_file = null;
    if ($("pipeVideo").files[0]) video_file = (await uploadFile($("pipeVideo").files[0])).file;
    if ($("pipeFace").files[0]) face_file = (await uploadFile($("pipeFace").files[0])).file;
    if ($("pipeImage").files[0]) image_file = (await uploadFile($("pipeImage").files[0])).file;
    const command = $("pipeCommand").value.trim();
    if (!command) throw new Error("명령어를 입력하세요.");
    setProgress(0.05, "작업 생성…");
    const job = await api("/api/jobs", {
      method: "POST",
      json: { job_type: "pipeline", command, video_file, face_file, image_file },
    });
    await pollJob(job.id);
  }));

  $("runFaceSwap").addEventListener("click", () => withBusy($("runFaceSwap"), async () => {
    if (!$("fsVideo").files[0] || !$("fsFace").files[0]) throw new Error("영상과 아이덴티티 사진이 필요합니다.");
    setProgress(0.02, "업로드 중…");
    const video_file = (await uploadFile($("fsVideo").files[0])).file;
    const face_file = (await uploadFile($("fsFace").files[0])).file;
    const quality = ($("fsQuality") && $("fsQuality").value) || "studio";
    const job = await api("/api/jobs", {
      method: "POST",
      json: { job_type: "face_swap", video_file, face_file, quality },
    });
    await pollJob(job.id);
  }));

  $("runCompose").addEventListener("click", () => withBusy($("runCompose"), async () => {
    if (!$("cVideo").files[0]) throw new Error("영상이 필요합니다.");
    setProgress(0.02, "업로드 중…");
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
      },
    });
    await pollJob(job.id);
  }));

  $("runImageGen").addEventListener("click", () => withBusy($("runImageGen"), async () => {
    const prompt = $("igPrompt").value.trim();
    if (!prompt) throw new Error("프롬프트를 입력하세요.");
    const job = await api("/api/jobs", {
      method: "POST",
      json: { job_type: "image_gen", prompt },
    });
    await pollJob(job.id);
  }));

  // Auto unlock if token saved
  const saved = getToken();
  if (saved) {
    tokenInput.value = saved;
    unlock();
  }
})();
