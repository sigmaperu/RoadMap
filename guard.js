(function () {
  const LOCK_URL = "https://sigmaperu.github.io/RoadMap/config/portal_lock.json";
  const BYPASS_KEY = "roadmap_coord_bypass";
  const ADMIN_PAGE = "admin.html";

  // Oculta la página de inmediato para evitar que se vea información antes de validar
  const hideStyle = document.createElement("style");
  hideStyle.id = "rm-guard-hide";
  hideStyle.textContent = "html { visibility: hidden !important; }";
  document.head.appendChild(hideStyle);

  function reveal() {
    const s = document.getElementById("rm-guard-hide");
    if (s) s.remove();
  }

  function injectCoordBanner() {
    const addBanner = () => {
      if (document.getElementById("rm-coord-pill")) return;
      const pill = document.createElement("a");
      pill.id = "rm-coord-pill";
      pill.href = ADMIN_PAGE;
      pill.textContent = "🔒 Portal bloqueado para flota (Vista Coordinador)";
      Object.assign(pill.style, {
        position: "fixed",
        bottom: "14px",
        right: "14px",
        zIndex: "999999",
        background: "#28174E",
        color: "#f89b22",
        border: "1px solid #f89b22",
        padding: "8px 14px",
        borderRadius: "999px",
        fontFamily: "'Segoe UI', Arial, sans-serif",
        fontSize: "12px",
        fontWeight: "700",
        textDecoration: "none",
        boxShadow: "0 6px 18px rgba(0,0,0,0.35)"
      });
      document.body.appendChild(pill);
    };
    if (document.body) addBanner();
    else document.addEventListener("DOMContentLoaded", addBanner);
  }

  function renderLockScreen(mensaje, actualizado) {
    const paint = () => {
      document.body.innerHTML = `
        <div style="min-height:100vh;display:flex;align-items:center;justify-content:center;background:#140c29;font-family:'Segoe UI',Arial,sans-serif;padding:20px;box-sizing:border-box;">
          <div style="max-width:440px;width:100%;background:#1e133b;border:1px solid rgba(255,255,255,0.12);border-top:4px solid #f89b22;border-radius:16px;padding:32px 26px;text-align:center;color:#ffffff;box-shadow:0 18px 40px rgba(0,0,0,0.45);">
            <div style="font-size:44px;margin-bottom:10px;">🔒</div>
            <div style="font-size:11px;letter-spacing:1.2px;text-transform:uppercase;color:#f89b22;font-weight:700;">RoadMap &bull; Distribución Lima</div>
            <h1 style="margin:8px 0 12px;font-size:21px;font-weight:800;">Acceso Temporalmente Pausado</h1>
            <p style="margin:0 0 18px;font-size:14px;line-height:1.5;color:#d4d4d8;">${mensaje || "Programación en validación operativa. Intenta nuevamente más tarde."}</p>
            ${actualizado ? `<div style="font-size:11.5px;color:#a1a1aa;margin-bottom:20px;">Última actualización: <b>${actualizado}</b></div>` : ""}
            <button onclick="location.reload()" style="background:#c61c27;color:#fff;border:none;padding:11px 22px;border-radius:10px;font-size:13px;font-weight:700;cursor:pointer;width:100%;">Verificar disponibilidad</button>
            <div style="margin-top:16px;">
              <a href="${ADMIN_PAGE}" style="color:#a1a1aa;font-size:11.5px;text-decoration:none;">Acceso Coordinador</a>
            </div>
          </div>
        </div>
      `;
      reveal();
    };
    if (document.body) paint();
    else document.addEventListener("DOMContentLoaded", paint);
  }

  fetch(`${LOCK_URL}?t=${Date.now()}`, { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : { bloqueado: false }))
    .then((cfg) => {
      if (cfg && cfg.bloqueado) {
        if (localStorage.getItem(BYPASS_KEY) === "1") {
          reveal();
          injectCoordBanner();
        } else {
          renderLockScreen(cfg.mensaje, cfg.actualizado);
        }
      } else {
        reveal();
      }
    })
    .catch(() => {
      reveal();
    });
})();
