(() => {
  const TOKEN_KEY = "memeforge_token";
  const PREFS_KEY = "memeforge_prefs_v1";

  const $ = (id) => document.getElementById(id);

  function loadPrefs() {
    try {
      return JSON.parse(localStorage.getItem(PREFS_KEY) || "{}") || {};
    } catch {
      return {};
    }
  }

  function savePrefs(p) {
    localStorage.setItem(PREFS_KEY, JSON.stringify(p));
  }

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }

  // Populate form
  const prefs = loadPrefs();
  $("prefPlatform").value = prefs.defaultPlatform || "instagram";
  $("prefConfirmStart").checked = !!prefs.confirmStart;
  $("prefShowAdvanced").checked = !!prefs.showAdvancedOpen;
  $("settingsToken").value = getToken();

  $("savePrefsBtn").addEventListener("click", () => {
    const next = {
      defaultPlatform: $("prefPlatform").value,
      confirmStart: $("prefConfirmStart").checked,
      showAdvancedOpen: $("prefShowAdvanced").checked,
    };
    savePrefs(next);
    $("prefsStatus").textContent = "저장됨";
    $("prefsStatus").className = "msg ok";
  });

  $("saveTokenBtn").addEventListener("click", () => {
    const t = $("settingsToken").value.trim();
    if (!t) {
      $("tokenStatus").textContent = "토큰을 입력하세요";
      $("tokenStatus").className = "msg bad";
      return;
    }
    localStorage.setItem(TOKEN_KEY, t);
    $("tokenStatus").textContent = "토큰 저장됨";
    $("tokenStatus").className = "msg ok";
    refreshServer();
  });

  $("clearTokenBtn").addEventListener("click", () => {
    localStorage.removeItem(TOKEN_KEY);
    $("settingsToken").value = "";
    $("tokenStatus").textContent = "토큰 삭제됨";
    $("tokenStatus").className = "msg";
    $("serverStatus").textContent = "토큰이 없어 서버 상세 상태를 불러올 수 없습니다.";
  });

  async function refreshServer() {
    const box = $("serverStatus");
    box.textContent = "불러오는 중…";
    try {
      const pub = await fetch("/api/config/public").then((r) => r.json());
      const openFree = !!(pub.is_open_free || pub.needs_token === false);
      const lines = [
        `앱: ${pub.app || "MemeForge"}`,
        `모드: ${pub.mode || "?"}`,
        `접속: ${openFree ? "무료 공개 (토큰 불필요)" : "토큰 필수"}`,
        `단계: ${pub.platform_phase || "?"}`,
        `로컬 자동잠금: ${pub.local_bootstrap_available ? "가능" : "불가"}`,
        `이미지 생성: ${pub.image_gen_enabled ? "ON" : "OFF (플레이스홀더)"}`,
        `얼굴 엔진 목록: ${(pub.face_engines || []).join(", ") || "?"}`,
        `활성 엔진: ${pub.face_engine_active || "?"}`,
      ];
      if (Array.isArray(pub.export_presets)) {
        lines.push(
          "플랫폼 프리셋: " + pub.export_presets.map((p) => p.id).join(", ")
        );
      }

      const token = getToken();
      const headers = token ? { "X-Access-Token": token } : {};
      const hRes = await fetch("/api/health", { headers });
      if (hRes.ok) {
        const h = await hRes.json();
        lines.push("---");
        lines.push(`업로드 한도: ${h.max_upload_mb} MB`);
        lines.push(`최대 영상 길이: ${h.max_video_seconds} 초`);
        lines.push(`기본 플랫폼(서버): ${h.face_swap_quality || "?"}`);
        lines.push(openFree ? "인증: 공개 무료" : "인증: 정상");
      } else {
        lines.push("---");
        lines.push(openFree ? "서버 health 실패" : "인증: 실패 (토큰을 확인하세요)");
      }

      box.textContent = lines.join("\n");
    } catch (e) {
      box.textContent = "서버에 연결할 수 없습니다. ./scripts/dev.sh 로 실행 중인지 확인하세요.\n" + e.message;
    }
  }

  $("refreshServerBtn").addEventListener("click", refreshServer);
  refreshServer();
})();
