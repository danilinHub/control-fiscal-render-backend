(function () {
  const DEFAULT_TIMEOUT_MS = 15000;
  const BELL_REFRESH_MS = 60000;
  let bellStyleInjected = false;
  let bellRefreshTimer = null;
  let bellDismissHandlerAttached = false;
  let headerDismissHandlerAttached = false;
  let dialogStyleInjected = false;
  let toastStyleInjected = false;
  let toastHost = null;
  const NAV_LABELS = Object.freeze({
    "/dashboard": "Dashboard",
    "/dashboard/alertas": "Centro de alertas",
    "/procesos": "Procesos",
    "/usuarios": "Usuarios",
    "/entidades": "Entidades",
    "/auditoria": "Auditoría",
    "/respaldos": "Respaldos",
    "/papelera": "Papelera",
    "/perfil": "Mi perfil",
  });
  const PRIMARY_NAV_PATHS = Object.freeze([
    "/dashboard",
    "/procesos",
    "/dashboard/alertas",
    "/perfil",
    "/usuarios",
    "/entidades",
    "/auditoria",
    "/respaldos",
    "/papelera",
  ]);
  const ADMIN_NAV_ITEMS = Object.freeze([
    { href: "/usuarios", label: NAV_LABELS["/usuarios"] },
    { href: "/entidades", label: NAV_LABELS["/entidades"] },
    { href: "/auditoria", label: NAV_LABELS["/auditoria"] },
    { href: "/respaldos", label: NAV_LABELS["/respaldos"] },
    { href: "/papelera", label: NAV_LABELS["/papelera"] },
  ]);
  const ADMIN_NAV_PATHS = Object.freeze(ADMIN_NAV_ITEMS.map((item) => item.href));
  const NAV_PERMISSION_MAP = Object.freeze({
    "/dashboard": "dashboard.view",
    "/dashboard/alertas": "alerts.view",
    "/procesos": "processes.view",
    "/perfil": "profile.view",
    "/usuarios": "users.view",
    "/entidades": "entities.view",
    "/auditoria": "audit.view",
    "/respaldos": "backups.view",
    "/papelera": "trash.view",
  });

  function normalizePermissions(user) {
    return new Set(Array.isArray(user?.permissions) ? user.permissions : []);
  }

  function hasPermission(user, permission) {
    if (!permission) return true;
    return normalizePermissions(user).has(permission);
  }

  function hasAnyPermission(user, permissions) {
    return Array.isArray(permissions) && permissions.some((permission) => hasPermission(user, permission));
  }

  function canAccessPath(user, href) {
    return hasPermission(user, NAV_PERMISSION_MAP[href]);
  }

  async function parseJson(response) {
    return response.json().catch(() => ({}));
  }

  function redirectToLogin() {
    window.location.href = "/login";
  }

  async function fetchJson(url, options = {}) {
    const controller = new AbortController();
    const timeoutMs = options.timeoutMs || DEFAULT_TIMEOUT_MS;
    const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

    let response;
    try {
      response = await fetch(url, {
        credentials: "same-origin",
        headers: {
          Accept: "application/json",
          ...(options.body ? { "Content-Type": "application/json" } : {}),
          ...(options.headers || {}),
        },
        ...options,
        signal: controller.signal,
      });
    } catch (error) {
      if (error?.name === "AbortError") {
        throw new Error("El servidor está tardando demasiado. Recarga la página e intenta otra vez.");
      }
      throw error;
    } finally {
      window.clearTimeout(timeoutId);
    }

    if (response.status === 401) {
      redirectToLogin();
      throw new Error("Tu sesión venció. Vuelve a iniciar sesión.");
    }

    const payload = await parseJson(response);
    if (!response.ok) {
      throw new Error(payload.detail || "No fue posible completar la solicitud.");
    }
    return payload;
  }

  async function loadCurrentUser() {
    const payload = await fetchJson("/api/v1/auth/me");
    return payload.user;
  }

  async function login(email, password) {
    const payload = await fetchJson("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    return payload.user;
  }

  async function logout() {
    await fetch("/api/v1/auth/logout", {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    }).catch(() => null);
    redirectToLogin();
  }

  function ensureToastHost() {
    if (!toastStyleInjected) {
      const style = document.createElement("style");
      style.dataset.cfToast = "true";
      style.textContent = `
        .cf-toast-host {
          position: fixed;
          top: 22px;
          right: 22px;
          z-index: 2000;
          display: grid;
          gap: 12px;
          width: min(360px, calc(100vw - 28px));
          pointer-events: none;
        }

        .cf-toast {
          display: grid;
          grid-template-columns: auto 1fr auto;
          align-items: start;
          gap: 12px;
          padding: 14px 16px;
          border-radius: 18px;
          background: rgba(255, 255, 255, 0.98);
          border: 1px solid rgba(0, 36, 143, 0.12);
          box-shadow: 0 18px 34px rgba(0, 36, 143, 0.16);
          color: #07163f;
          pointer-events: auto;
          animation: cf-toast-enter 180ms ease;
        }

        .cf-toast.success {
          border-color: rgba(0, 123, 255, 0.24);
        }

        .cf-toast.error {
          border-color: rgba(143, 0, 33, 0.18);
          background: rgba(255, 243, 245, 0.98);
          color: #8f0021;
        }

        .cf-toast-icon {
          width: 28px;
          height: 28px;
          display: grid;
          place-items: center;
          border-radius: 999px;
          font-size: 0.92rem;
          font-weight: 900;
          color: #00248f;
          background: rgba(184, 234, 255, 0.78);
        }

        .cf-toast.error .cf-toast-icon {
          color: #8f0021;
          background: rgba(255, 221, 229, 0.92);
        }

        .cf-toast-body {
          display: grid;
          gap: 4px;
        }

        .cf-toast-title {
          font-size: 0.85rem;
          font-weight: 900;
          letter-spacing: 0.02em;
          text-transform: uppercase;
        }

        .cf-toast-message {
          font-size: 0.95rem;
          line-height: 1.45;
        }

        .cf-toast-close {
          border: 0;
          background: transparent;
          color: inherit;
          cursor: pointer;
          font: inherit;
          font-size: 1.1rem;
          opacity: 0.62;
        }

        .cf-toast-close:hover {
          opacity: 1;
        }

        @keyframes cf-toast-enter {
          from {
            opacity: 0;
            transform: translateY(-8px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }
      `;
      document.head.appendChild(style);
      toastStyleInjected = true;
    }

    if (!toastHost || !document.body.contains(toastHost)) {
      toastHost = document.createElement("div");
      toastHost.className = "cf-toast-host";
      document.body.appendChild(toastHost);
    }
    return toastHost;
  }

  function notify(message, type = "success", options = {}) {
    if (!message) return;
    const host = ensureToastHost();
    const toast = document.createElement("div");
    const tone = type === "error" ? "error" : "success";
    const title = tone === "error" ? "No guardado" : "Guardado";
    const icon = tone === "error" ? "!" : "✓";
    const timeoutMs = Number(options.timeoutMs || (tone === "error" ? 5200 : 3200));

    toast.className = `cf-toast ${tone}`;
    toast.innerHTML = `
      <div class="cf-toast-icon" aria-hidden="true">${icon}</div>
      <div class="cf-toast-body">
        <div class="cf-toast-title">${title}</div>
        <div class="cf-toast-message">${message}</div>
      </div>
      <button class="cf-toast-close" type="button" aria-label="Cerrar notificación">×</button>
    `;

    const removeToast = () => {
      if (toast.isConnected) {
        toast.remove();
      }
    };

    toast.querySelector(".cf-toast-close")?.addEventListener("click", removeToast);
    host.appendChild(toast);
    window.setTimeout(removeToast, timeoutMs);
  }

  function fillSessionSlot(options) {
    if (!options || !options.user) return;

    const nameNode = options.nameId ? document.getElementById(options.nameId) : null;
    const roleNode = options.roleId ? document.getElementById(options.roleId) : null;
    const buttonNode = options.logoutId ? document.getElementById(options.logoutId) : null;

    if (nameNode) {
      nameNode.textContent = options.user.nombre;
    }
    if (roleNode) {
      roleNode.textContent = options.user.rol_nombre || "Usuario";
    }
    if (buttonNode) {
      const sessionContainer = buttonNode.closest(".session-box, .session-card");
      if (sessionContainer) {
        sessionContainer.querySelectorAll(".cf-profile-avatar, .cf-profile-meta, .cf-profile-caret").forEach((node) => node.remove());
      }
      buttonNode.textContent = "Cerrar sesión";
      buttonNode.addEventListener("click", logout);
    }
  }

  function syncAdminVisibility(user) {
    document.querySelectorAll("[data-admin-nav]").forEach((node) => {
      const href = (node.getAttribute("href") || "").trim();
      const shouldHide = !canAccessPath(user, href);
      if (shouldHide) {
        node.remove();
        return;
      }
      node.hidden = shouldHide;
      node.style.display = shouldHide ? "none" : "";
      node.setAttribute("aria-hidden", shouldHide ? "true" : "false");
    });
  }

  function ensureBrandCopy(root = document) {
    root.querySelectorAll(".cf-brand-copy").forEach((node) => node.remove());
  }

  function promoteSidebarToTopbar() {
    const shell = document.querySelector(".shell");
    const appShell = shell?.querySelector(".app-shell");
    const sidebar = appShell?.querySelector(".sidebar");
    if (!shell || !appShell || !sidebar || document.querySelector(".topbar")) return;

    const brand = sidebar.querySelector(".sidebar-brand");
    const nav = sidebar.querySelector(".sidebar-nav");
    const session = sidebar.querySelector(".session-card");
    if (!brand || !nav || !session) return;

    const header = document.createElement("div");
    header.className = "topbar cf-global-header";

    brand.classList.remove("sidebar-brand");
    brand.classList.add("brand");
    const mark = brand.querySelector(".sidebar-mark");
    if (mark) {
      mark.classList.remove("sidebar-mark");
      mark.classList.add("brand-mark");
    }

    nav.classList.remove("sidebar-nav");
    nav.classList.add("nav-links");

    session.classList.remove("session-card");
    session.classList.add("session-box");

    header.append(brand, nav, session);
    shell.insertBefore(header, appShell);
    sidebar.classList.add("cf-sidebar-secondary");
    appShell.classList.add("has-global-header");
  }

  function ensureHeaderGroups(topbar) {
    if (!topbar) return {};

    let brandGroup = topbar.querySelector("[data-header-brand-group]");
    let navGroup = topbar.querySelector("[data-header-nav-group]");
    let metaGroup = topbar.querySelector("[data-header-meta-group]");

    if (!brandGroup) {
      brandGroup = document.createElement("div");
      brandGroup.className = "cf-header-brand-group";
      brandGroup.setAttribute("data-header-brand-group", "true");
    }
    if (!navGroup) {
      navGroup = document.createElement("div");
      navGroup.className = "cf-header-nav-group";
      navGroup.setAttribute("data-header-nav-group", "true");
    }
    if (!metaGroup) {
      metaGroup = document.createElement("div");
      metaGroup.className = "cf-header-meta-group";
      metaGroup.setAttribute("data-header-meta-group", "true");
    }

    const brand = topbar.querySelector(".brand");
    const nav = topbar.querySelector(".nav-links");
    const session = topbar.querySelector(".session-box");
    const bellHost = topbar.querySelector("[data-notification-bell-host]");
    const adminMenu = topbar.querySelector("[data-admin-more]");

    if (brand && brand.parentElement !== brandGroup) {
      brandGroup.appendChild(brand);
    }
    if (nav && nav.parentElement !== navGroup) {
      navGroup.appendChild(nav);
    }
    if (adminMenu && adminMenu.parentElement !== navGroup) {
      navGroup.appendChild(adminMenu);
    }
    if (bellHost && bellHost.parentElement !== metaGroup) {
      metaGroup.appendChild(bellHost);
    }
    if (session && session.parentElement !== metaGroup) {
      metaGroup.appendChild(session);
    }

    topbar.replaceChildren(brandGroup, navGroup, metaGroup);
    return { brandGroup, navGroup, metaGroup };
  }

  function ensureAdminDock(user) {
    document.querySelectorAll("[data-admin-dock]").forEach((node) => node.remove());
    document.querySelectorAll("[data-page-body-layout]").forEach((layout) => {
      const main = layout.querySelector("[data-page-main]");
      if (main) {
        while (main.firstChild) {
          layout.parentElement.insertBefore(main.firstChild, layout);
        }
      }
      layout.remove();
    });
  }

  function adminMoreIconMarkup() {
    return `
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M6 4.5A1.5 1.5 0 1 1 6 7.5 1.5 1.5 0 0 1 6 4.5Zm6 0A1.5 1.5 0 1 1 12 7.5 1.5 1.5 0 0 1 12 4.5Zm6 0A1.5 1.5 0 1 1 18 7.5 1.5 1.5 0 0 1 18 4.5ZM6 10.5A1.5 1.5 0 1 1 6 13.5 1.5 1.5 0 0 1 6 10.5Zm6 0A1.5 1.5 0 1 1 12 13.5 1.5 1.5 0 0 1 12 10.5Zm6 0A1.5 1.5 0 1 1 18 13.5 1.5 1.5 0 0 1 18 10.5ZM6 16.5A1.5 1.5 0 1 1 6 19.5 1.5 1.5 0 0 1 6 16.5Zm6 0A1.5 1.5 0 1 1 12 19.5 1.5 1.5 0 0 1 12 16.5Zm6 0A1.5 1.5 0 1 1 18 19.5 1.5 1.5 0 0 1 18 16.5Z"></path>
      </svg>
    `;
  }

  function closeAdminMenu() {
    document.querySelectorAll("[data-admin-more].is-open").forEach((node) => {
      node.classList.remove("is-open");
      node.querySelector("[data-admin-more-toggle]")?.setAttribute("aria-expanded", "false");
    });
  }

  function ensureHeaderDismissHandler() {
    if (headerDismissHandlerAttached) return;
    document.addEventListener("click", (event) => {
      if (!event.target?.closest?.("[data-admin-more]")) {
        closeAdminMenu();
      }
    });
    headerDismissHandlerAttached = true;
  }

  function ensureAdminMenu(user) {
    const topbar = document.querySelector(".topbar");
    if (!topbar) return null;
    const { navGroup } = ensureHeaderGroups(topbar);

    const allowedItems = ADMIN_NAV_ITEMS.filter((item) => canAccessPath(user, item.href));
    const existing = topbar.querySelector("[data-admin-more]");
    if (!allowedItems.length) {
      existing?.remove();
      return null;
    }

    let wrapper = existing;
    if (!wrapper) {
      wrapper = document.createElement("div");
      wrapper.className = "cf-admin-menu";
      wrapper.setAttribute("data-admin-more", "true");
      navGroup?.appendChild(wrapper);
    }

    wrapper.innerHTML = `
      <button type="button" class="cf-admin-menu-toggle" data-admin-more-toggle aria-expanded="false">
        ${adminMoreIconMarkup()}
        <span>Más</span>
        <span class="cf-admin-menu-caret" aria-hidden="true">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M7.41 8.59 12 13.17l4.59-4.58L18 10l-6 6-6-6z"></path>
          </svg>
        </span>
      </button>
      <div class="cf-admin-menu-panel">
        ${allowedItems
          .map(
            (item) => `
              <a href="${item.href}" class="${window.location.pathname === item.href ? "active" : ""}">
                ${item.label}
              </a>
            `
          )
          .join("")}
      </div>
    `;

    wrapper.querySelector("[data-admin-more-toggle]")?.addEventListener("click", (event) => {
      event.preventDefault();
      const isOpen = wrapper.classList.contains("is-open");
      closeAdminMenu();
      closeBellPanel();
      wrapper.classList.toggle("is-open", !isOpen);
      wrapper
        .querySelector("[data-admin-more-toggle]")
        ?.setAttribute("aria-expanded", String(!isOpen));
    });
    ensureHeaderDismissHandler();
    return wrapper;
  }

  function navIconMarkup(href) {
    const icons = {
      "/dashboard": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 10.5 12 4l8 6.5v8.5a1 1 0 0 1-1 1h-4.5v-6h-5v6H5a1 1 0 0 1-1-1z"></path>
        </svg>
      `,
      "/dashboard/alertas": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 3a5 5 0 0 0-5 5v2.1c0 .8-.24 1.58-.69 2.22L4.5 15.2A1 1 0 0 0 5.3 16.8h13.4a1 1 0 0 0 .8-1.6l-1.81-2.87A3.98 3.98 0 0 1 17 10.1V8a5 5 0 0 0-5-5Zm0 18a2.75 2.75 0 0 0 2.58-1.8h-5.16A2.75 2.75 0 0 0 12 21Z"></path>
        </svg>
      `,
      "/procesos": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M7 3.5A1.5 1.5 0 0 1 8.5 2h7A1.5 1.5 0 0 1 17 3.5V5h1.5A2.5 2.5 0 0 1 21 7.5v12A2.5 2.5 0 0 1 18.5 22h-13A2.5 2.5 0 0 1 3 19.5v-12A2.5 2.5 0 0 1 5.5 5H7Zm1.5 0V5h7V3.5Zm-1 6.5h9a.75.75 0 1 0 0-1.5h-9a.75.75 0 0 0 0 1.5Zm0 4h9a.75.75 0 1 0 0-1.5h-9a.75.75 0 0 0 0 1.5Zm0 4h6a.75.75 0 1 0 0-1.5h-6a.75.75 0 0 0 0 1.5Z"></path>
        </svg>
      `,
      "/usuarios": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M9.5 12a4 4 0 1 1 0-8 4 4 0 0 1 0 8Zm7 1a3 3 0 1 1 0-6 3 3 0 0 1 0 6ZM3 19.5A4.5 4.5 0 0 1 7.5 15h4A4.5 4.5 0 0 1 16 19.5V21H3Zm11 1.5v-1.2A5.95 5.95 0 0 0 12.54 16h1.96A4.5 4.5 0 0 1 19 20.5V21Z"></path>
        </svg>
      `,
      "/entidades": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 21V6.5A1.5 1.5 0 0 1 5.5 5H10V3.5A1.5 1.5 0 0 1 11.5 2h7A1.5 1.5 0 0 1 20 3.5V21h-3v-4h-3v4Zm8-15h2V4h-2Zm-4 4h2V8H8Zm4 0h2V8h-2Zm4 0h2V8h-2Zm-8 4h2v-2H8Zm4 0h2v-2h-2Zm4 0h2v-2h-2Z"></path>
        </svg>
      `,
      "/auditoria": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 2 4 5v6c0 5.2 3.3 9.94 8 11 4.7-1.06 8-5.8 8-11V5Zm3.53 8.03-4.24 4.24a.75.75 0 0 1-1.06 0L8.47 12.5a.75.75 0 1 1 1.06-1.06l1.17 1.17 3.71-3.71a.75.75 0 0 1 1.06 1.06Z"></path>
        </svg>
      `,
      "/respaldos": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6 4h9.5L20 8.5V19a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm8 1.5V9h3.5ZM8 12h8v-1.5H8Zm0 4h8v-1.5H8Z"></path>
        </svg>
      `,
      "/papelera": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M9 3h6l1 2h4v2H4V5h4Zm1 6h2v9h-2Zm4 0h2v9h-2ZM7 9h2v9H7Zm-1 12a2 2 0 0 1-2-2V7h16v12a2 2 0 0 1-2 2Z"></path>
        </svg>
      `,
      "/perfil": `
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 12a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9Zm0 2c4.42 0 8 2.02 8 4.5V21H4v-2.5C4 16.02 7.58 14 12 14Z"></path>
        </svg>
      `,
    };
    return icons[href] || "";
  }

  function decorateNavigationLinks() {
    document.querySelectorAll(".nav-links a, .sidebar-nav a").forEach((link) => {
      const href = link.getAttribute("href") || "";
      const label = (link.textContent || "").trim();
      if (!label) return;
      if (link.querySelector(".cf-nav-label")) return;
      const icon = navIconMarkup(href);
      link.innerHTML = `${icon}<span class="cf-nav-label">${label}</span>`;
    });
  }

  function ensureBellStyles() {
    if (bellStyleInjected) return;
    const style = document.createElement("style");
    style.textContent = `
      .shell {
        max-width: 1480px !important;
      }
      .cf-global-header,
      .topbar {
        position: static !important;
        display: flex !important;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        width: 100%;
        min-height: auto;
        margin-bottom: 20px;
        padding: 0;
        border: 0;
        border-radius: 0;
        background: transparent;
        box-shadow: none;
        backdrop-filter: none;
      }
      .cf-header-brand-group,
      .cf-header-nav-group,
      .cf-header-meta-group {
        display: contents;
      }
      .topbar .brand,
      .cf-global-header .brand {
        display: grid !important;
        justify-items: center;
        width: 100% !important;
        max-width: 290px !important;
        padding: 14px 12px !important;
        overflow: hidden;
        border-radius: 28px !important;
        background: rgba(255, 255, 255, 0.98) !important;
        border: 1px solid rgba(184, 234, 255, 0.42) !important;
        box-shadow: 0 16px 28px rgba(0, 36, 143, 0.12) !important;
      }
      .topbar .brand-mark,
      .cf-global-header .brand-mark {
        width: 100% !important;
        max-width: 240px !important;
        overflow: hidden;
        border-radius: 24px !important;
        background: rgba(255, 255, 255, 0.98) !important;
      }
      .topbar .brand-mark img,
      .cf-global-header .brand-mark img {
        width: 100%;
        height: auto;
        display: block;
        border-radius: 24px !important;
        object-fit: contain;
      }
      .cf-brand-copy {
        display: none !important;
      }
      .cf-bell-link {
        position: relative;
        display: inline-flex;
        align-items: center;
      }
      .cf-bell-host {
        display: inline-flex;
        align-items: center;
      }
      .cf-bell-host--topbar { display: inline-flex; align-items: center; }
      .cf-bell-host--sidebar {
        display: block;
        margin-top: 16px;
      }
      .topbar .nav-links {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
      }
      .topbar .nav-links a {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 0;
        text-decoration: none !important;
        min-width: 0;
        height: auto;
        padding: 10px 14px !important;
        font-size: 1rem;
        font-weight: 700 !important;
        white-space: normal;
        text-align: center;
        border-radius: 999px !important;
        border: 1px solid rgba(33, 71, 96, 0.12) !important;
        background: rgba(255, 255, 255, 0.68) !important;
        color: #00248f !important;
      }
      .topbar .nav-links a svg,
      .sidebar-nav a svg { display: none !important; }
      .topbar .nav-links a.active {
        background: #00248f !important;
        color: white !important;
        border-color: transparent !important;
      }
      .cf-admin-menu { display: none !important; }
      .topbar .nav-links a[hidden],
      .sidebar-nav a[hidden],
      [data-admin-nav][hidden] {
        display: none !important;
      }
      .topbar .session-box,
      .cf-global-header .session-box,
      .topbar .session-card,
      .cf-global-header .session-card,
      .session-box,
      .session-card {
        position: static !important;
        display: grid !important;
        gap: 8px;
        width: auto !important;
        min-width: 230px;
        padding: 14px 16px !important;
        border-radius: 22px !important;
        background: rgba(255, 255, 255, 0.92) !important;
        border: 1px solid rgba(0, 36, 143, 0.08) !important;
        box-shadow: 0 14px 26px rgba(0, 36, 143, 0.08) !important;
      }
      .session-box .session-name,
      .session-card .session-name {
        display: block !important;
        font-size: 1rem;
        font-weight: 800;
        color: #00248f;
      }
      .session-box .session-role,
      .session-card .session-role {
        display: block !important;
        width: fit-content;
        padding: 5px 10px;
        border-radius: 999px;
        background: rgba(184, 234, 255, 0.72);
        color: #00248f;
        font-size: 0.82rem;
        font-weight: 700;
      }
      .session-box .logout-button,
      .session-card .logout-button {
        width: fit-content;
        border: 0;
        border-radius: 999px !important;
        padding: 10px 14px !important;
        font: inherit;
        font-weight: 800;
        color: white !important;
        cursor: pointer;
        background: linear-gradient(135deg, #00248f, #007bff) !important;
        box-shadow: none !important;
      }
      .cf-page-body-layout { display: block !important; margin-top: 0; }
      .cf-page-main {
        min-width: 0;
        display: grid;
        gap: 22px;
      }
      .cf-admin-sidebox { display: none !important; }
      .cf-bell-button {
        display: inline-flex;
        align-items: center;
        justify-content: space-between;
        gap: 14px;
        border: 1px solid rgba(0, 36, 143, 0.12);
        background: rgba(255, 255, 255, 0.92);
        color: #00248f;
        border-radius: 999px;
        min-width: 230px;
        min-height: 54px;
        padding: 10px 16px;
        font: inherit;
        font-size: 0.92rem;
        font-weight: 800;
        cursor: pointer;
        box-shadow: 0 14px 26px rgba(0, 36, 143, 0.08);
      }
      .cf-bell-button .cf-bell-main {
        display: inline-flex;
        align-items: center;
        gap: 8px;
      }
      .cf-bell-icon {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 34px;
        height: 34px;
        border-radius: 12px;
        background: rgba(184, 234, 255, 0.6);
      }
      .cf-bell-icon svg {
        width: 1rem;
        height: 1rem;
        fill: #00248f;
      }
      .cf-bell-label {
        font-weight: 900;
      }
      .cf-bell-link.is-sidebar {
        display: block;
        width: 100%;
      }
      .cf-bell-link.is-sidebar .cf-bell-button {
        width: 100%;
        justify-content: space-between;
        border-radius: 16px;
        padding: 12px 14px;
        min-width: 0;
        min-height: 60px;
      }
      .cf-bell-link.is-sidebar .cf-bell-panel {
        left: 0;
        right: auto;
        width: min(420px, calc(100vw - 48px));
      }
      .cf-bell-badge {
        min-width: 30px;
        height: 26px;
        padding: 0 8px;
        border-radius: 999px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        background: linear-gradient(135deg, #9b132d, #e65273);
        color: white;
        font-size: 0.76rem;
        font-weight: 800;
        box-shadow: 0 10px 18px rgba(155, 19, 45, 0.22);
      }
      .cf-bell-badge.is-zero {
        background: rgba(0, 36, 143, 0.14);
        color: #00248f;
        box-shadow: none;
      }
      .cf-bell-panel {
        position: absolute;
        right: 0;
        top: calc(100% + 12px);
        width: min(440px, calc(100vw - 32px));
        padding: 18px;
        border-radius: 24px;
        border: 1px solid rgba(0, 36, 143, 0.12);
        background: rgba(255, 255, 255, 0.98);
        box-shadow: 0 28px 48px rgba(0, 36, 143, 0.18);
        backdrop-filter: blur(10px);
        display: none;
        z-index: 60;
      }
      .cf-bell-link.is-open .cf-bell-panel {
        display: block;
      }
      .cf-bell-panel h4 {
        margin: 0 0 6px;
        color: #00248f;
        font-size: 1rem;
      }
      .cf-bell-panel p {
        margin: 0;
        color: #466187;
        font-size: 0.9rem;
      }
      .cf-bell-stats {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
        margin-top: 14px;
      }
      .cf-bell-stat {
        padding: 12px 14px;
        border-radius: 18px;
        background: linear-gradient(180deg, #ffffff, #f3faff);
        border: 1px solid rgba(0, 36, 143, 0.1);
      }
      .cf-bell-stat strong {
        display: block;
        color: #00248f;
        font-size: 1.15rem;
      }
      .cf-bell-stat span {
        color: #53709b;
        font-size: 0.84rem;
        font-weight: 700;
      }
      .cf-bell-list {
        display: grid;
        gap: 10px;
        margin-top: 16px;
      }
      .cf-bell-item {
        padding: 12px 14px;
        border-radius: 18px;
        background: #f9fcff;
        border: 1px solid rgba(0, 36, 143, 0.08);
      }
      .cf-bell-item-title {
        display: flex;
        justify-content: space-between;
        gap: 8px;
        font-weight: 800;
        color: #00248f;
      }
      .cf-bell-item-meta {
        margin-top: 6px;
        color: #4d668e;
        font-size: 0.88rem;
      }
      .cf-bell-empty {
        margin-top: 14px;
        padding: 14px;
        border-radius: 18px;
        background: #f7fbff;
        color: #53709b;
        border: 1px dashed rgba(0, 36, 143, 0.14);
        font-weight: 700;
      }
      .cf-bell-footer {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
        margin-top: 16px;
        padding-top: 14px;
        border-top: 1px solid rgba(0, 36, 143, 0.08);
      }
      .cf-bell-footer a {
        text-decoration: none;
        color: #007bff;
        font-weight: 800;
      }
      .cf-sidebar-secondary { display: none !important; }
      .cf-sidebar-secondary .sidebar-section {
        margin-top: 0;
        margin-bottom: 18px;
        padding: 18px;
        border-radius: 26px;
        border: 1px solid rgba(0, 36, 143, 0.12);
        background: rgba(255, 255, 255, 0.96);
        box-shadow: 0 18px 34px rgba(0, 36, 143, 0.08);
      }
      .cf-sidebar-secondary .sidebar-label {
        color: #496391;
      }
      .cf-sidebar-secondary .sidebar-card {
        background: rgba(184, 234, 255, 0.18);
        border: 1px solid rgba(0, 36, 143, 0.08);
      }
      .cf-sidebar-secondary .sidebar-card .k {
        color: #496391;
      }
      .cf-sidebar-secondary .sidebar-card .v {
        color: #00248f;
      }
      .cf-sidebar-secondary .sidebar-note {
        color: #496391;
      }
      .has-global-header { margin-top: 0; }
      .has-global-header.app-shell {
        grid-template-columns: minmax(0, 1fr) !important;
      }
      .has-global-header .sidebar {
        display: none !important;
      }
      .has-global-header .content-shell {
        grid-column: 1 / -1;
      }
      @media (max-width: 1180px) {
        .cf-global-header,
        .topbar {
          position: static;
          display: flex !important;
          flex-wrap: wrap;
          gap: 14px;
        }
        .topbar .brand,
        .cf-global-header .brand {
          width: 100% !important;
        }
        .topbar .nav-links {
          justify-content: flex-start;
        }
        .cf-bell-host--topbar {
          width: 100%;
          justify-content: flex-start;
        }
        .cf-bell-button {
          min-width: min(360px, 100%);
          width: 100%;
        }
        .cf-page-body-layout {
          grid-template-columns: 1fr;
        }
        .cf-bell-host--topbar,
        .session-box,
        .session-card {
          width: 100%;
        }
      }
    `;
    document.head.appendChild(style);
    bellStyleInjected = true;
  }

  function ensureDialogStyles() {
    if (dialogStyleInjected) return;
    const style = document.createElement("style");
    style.textContent = `
      .cf-dialog-overlay {
        position: fixed;
        inset: 0;
        z-index: 1200;
        background: rgba(7, 20, 52, 0.36);
        backdrop-filter: blur(6px);
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 20px;
      }
      .cf-dialog-card {
        width: min(520px, 100%);
        border-radius: 24px;
        background: white;
        border: 1px solid rgba(0, 36, 143, 0.12);
        box-shadow: 0 26px 50px rgba(0, 36, 143, 0.18);
        padding: 24px;
      }
      .cf-dialog-card h3 {
        margin: 0 0 8px;
        color: #00248f;
        font-size: 1.2rem;
      }
      .cf-dialog-card p {
        margin: 0;
        color: #4b5563;
        line-height: 1.5;
      }
      .cf-dialog-card textarea,
      .cf-dialog-card input {
        width: 100%;
        margin-top: 16px;
        min-height: 120px;
        resize: vertical;
        padding: 14px 16px;
        border-radius: 16px;
        border: 1px solid rgba(0, 36, 143, 0.14);
        background: #f8fbff;
        color: #0f172a;
        font: inherit;
      }
      .cf-dialog-card input {
        min-height: auto;
      }
      .cf-dialog-actions {
        display: flex;
        justify-content: flex-end;
        gap: 10px;
        margin-top: 18px;
      }
      .cf-dialog-btn {
        border: none;
        border-radius: 999px;
        padding: 11px 18px;
        font: inherit;
        font-weight: 700;
        cursor: pointer;
      }
      .cf-dialog-btn.cancel {
        background: rgba(184, 234, 255, 0.72);
        color: #00248f;
      }
      .cf-dialog-btn.confirm {
        background: linear-gradient(135deg, #007bff, #00248f);
        color: white;
      }
      .cf-dialog-btn.confirm.danger {
        background: linear-gradient(135deg, #c0395f, #8f1238);
      }
    `;
    document.head.appendChild(style);
    dialogStyleInjected = true;
  }

  function closeDialog(overlay) {
    overlay?.remove();
  }

  function confirmDialog(options = {}) {
    ensureDialogStyles();
    return new Promise((resolve) => {
      const overlay = document.createElement("div");
      overlay.className = "cf-dialog-overlay";
      overlay.innerHTML = `
        <div class="cf-dialog-card" role="dialog" aria-modal="true">
          <h3>${options.title || "Confirmar acción"}</h3>
          <p>${options.message || "¿Quieres continuar?"}</p>
          <div class="cf-dialog-actions">
            <button type="button" class="cf-dialog-btn cancel" data-dialog-cancel>${options.cancelLabel || "Cancelar"}</button>
            <button type="button" class="cf-dialog-btn confirm ${options.tone === "danger" ? "danger" : ""}" data-dialog-confirm>${options.confirmLabel || "Continuar"}</button>
          </div>
        </div>
      `;
      document.body.appendChild(overlay);

      const finish = (value) => {
        closeDialog(overlay);
        resolve(value);
      };

      overlay.addEventListener("click", (event) => {
        if (event.target === overlay) finish(false);
      });
      overlay.querySelector("[data-dialog-cancel]").addEventListener("click", () => finish(false));
      overlay.querySelector("[data-dialog-confirm]").addEventListener("click", () => finish(true));
    });
  }

  function promptDialog(options = {}) {
    ensureDialogStyles();
    return new Promise((resolve) => {
      const overlay = document.createElement("div");
      overlay.className = "cf-dialog-overlay";
      const multiline = options.multiline !== false;
      overlay.innerHTML = `
        <div class="cf-dialog-card" role="dialog" aria-modal="true">
          <h3>${options.title || "Completa este dato"}</h3>
          <p>${options.message || ""}</p>
          ${
            multiline
              ? `<textarea data-dialog-input placeholder="${options.placeholder || ""}">${options.defaultValue || ""}</textarea>`
              : `<input data-dialog-input type="text" placeholder="${options.placeholder || ""}" value="${options.defaultValue || ""}" />`
          }
          <div class="cf-dialog-actions">
            <button type="button" class="cf-dialog-btn cancel" data-dialog-cancel>${options.cancelLabel || "Cancelar"}</button>
            <button type="button" class="cf-dialog-btn confirm ${options.tone === "danger" ? "danger" : ""}" data-dialog-confirm>${options.confirmLabel || "Guardar"}</button>
          </div>
        </div>
      `;
      document.body.appendChild(overlay);

      const input = overlay.querySelector("[data-dialog-input]");
      if (input) {
        input.focus();
        if (typeof input.select === "function" && !multiline) {
          input.select();
        }
      }

      const finish = (value) => {
        closeDialog(overlay);
        resolve(value);
      };

      overlay.addEventListener("click", (event) => {
        if (event.target === overlay) finish(null);
      });
      overlay.querySelector("[data-dialog-cancel]").addEventListener("click", () => finish(null));
      overlay.querySelector("[data-dialog-confirm]").addEventListener("click", () => {
        finish(input ? input.value : "");
      });
    });
  }

  function closeBellPanel() {
    document
      .querySelectorAll("[data-notification-bell].is-open")
      .forEach((node) => node.classList.remove("is-open"));
  }

  function removeNotificationBell() {
    closeBellPanel();
    document.querySelectorAll("[data-notification-bell]").forEach((node) => node.remove());
    document.querySelectorAll("[data-notification-bell-host]").forEach((node) => node.remove());
    if (bellRefreshTimer) {
      window.clearInterval(bellRefreshTimer);
      bellRefreshTimer = null;
    }
  }

  function bellRelativeLabel(days) {
    const parsed = Number(days || 0);
    if (parsed < 0) {
      return `Vencido hace ${Math.abs(parsed)} día(s)`;
    }
    if (parsed === 0) {
      return "Vence hoy";
    }
    return `Vence en ${parsed} día(s)`;
  }

  function ensureBellDismissHandler() {
    if (bellDismissHandlerAttached) return;
    document.addEventListener("click", (event) => {
      const wrapper = event.target?.closest?.("[data-notification-bell]");
      if (!wrapper) {
        closeBellPanel();
      }
      if (!event.target?.closest?.("[data-admin-more]")) {
        closeAdminMenu();
      }
    });
    bellDismissHandlerAttached = true;
  }

  function ensureBellHost() {
    const existing = document.querySelector("[data-notification-bell-host]");
    if (existing) return existing;

    const sidebarSession = document.querySelector(".session-card");
    if (sidebarSession) {
      const host = document.createElement("div");
      host.className = "cf-bell-host cf-bell-host--sidebar";
      host.setAttribute("data-notification-bell-host", "true");
      sidebarSession.insertAdjacentElement("afterend", host);
      return host;
    }

    const topbar = document.querySelector(".topbar");
    if (topbar) {
      const host = document.createElement("div");
      host.className = "cf-bell-host cf-bell-host--topbar";
      host.setAttribute("data-notification-bell-host", "true");
      const sessionBox = topbar.querySelector(".session-box");
      const nav = topbar.querySelector(".nav-links");
      if (sessionBox) {
        topbar.insertBefore(host, sessionBox);
      } else if (nav && nav.nextSibling) {
        topbar.insertBefore(host, nav.nextSibling);
      } else {
        topbar.appendChild(host);
      }
      return host;
    }

    return null;
  }

  function organizeNavigation(user) {
    document.querySelectorAll(".nav-links, .sidebar-nav").forEach((nav) => {
      const links = Array.from(nav.querySelectorAll("a[href]"));
      if (!links.length) return;

      links.forEach((link) => {
        const href = link.getAttribute("href") || "";
        if (NAV_LABELS[href]) {
          link.textContent = NAV_LABELS[href];
        }
      });

      const linkByHref = new Map(
        links.map((item) => [(item.getAttribute("href") || "").trim(), item])
      );

      links.forEach((link) => {
        const href = (link.getAttribute("href") || "").trim();
        if (!canAccessPath(user, href)) {
          link.remove();
        }
      });

      PRIMARY_NAV_PATHS.forEach((href) => {
        const link = linkByHref.get(href);
        if (!link || !canAccessPath(user, href)) return;
        nav.appendChild(link);
      });
    });
  }

  function ensureBellLink() {
    const existing = document.querySelector("[data-notification-bell]");
    if (existing) return existing;

    const host = ensureBellHost();
    if (!host) return null;

    const bellLink = document.createElement("div");
    bellLink.className = "cf-bell-link";
    if (host.classList.contains("cf-bell-host--sidebar")) {
      bellLink.classList.add("is-sidebar");
    }
    bellLink.setAttribute("data-notification-bell", "true");
    bellLink.innerHTML = `
      <button type="button" class="cf-bell-button" data-notification-bell-toggle aria-expanded="false">
        <span class="cf-bell-main">
          <span class="cf-bell-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M12 3a5 5 0 0 0-5 5v2.1c0 .8-.24 1.58-.69 2.22L4.5 15.2A1 1 0 0 0 5.3 16.8h13.4a1 1 0 0 0 .8-1.6l-1.81-2.87A3.98 3.98 0 0 1 17 10.1V8a5 5 0 0 0-5-5Zm0 18a2.75 2.75 0 0 0 2.58-1.8h-5.16A2.75 2.75 0 0 0 12 21Z"></path>
            </svg>
          </span>
          <span class="cf-bell-label">Notificaciones</span>
        </span>
        <span class="cf-bell-badge is-zero" data-notification-bell-badge>0</span>
      </button>
      <div class="cf-bell-panel" data-notification-bell-panel>
        <h4>Resumen rápido de alertas</h4>
        <p>Consulta aquí el estado más importante sin salir de la pantalla actual.</p>
        <div class="cf-bell-stats" data-notification-bell-stats></div>
        <div class="cf-bell-list" data-notification-bell-list></div>
        <div class="cf-bell-empty" data-notification-bell-empty hidden>No hay alertas activas en este momento.</div>
        <div class="cf-bell-footer">
          <span data-notification-bell-updated>Actualizando...</span>
          <a href="/dashboard/alertas">Abrir centro de alertas</a>
        </div>
      </div>
    `;

    const toggle = bellLink.querySelector("[data-notification-bell-toggle]");
    toggle?.addEventListener("click", (event) => {
      event.preventDefault();
      const isOpen = bellLink.classList.contains("is-open");
      closeBellPanel();
      bellLink.classList.toggle("is-open", !isOpen);
      toggle.setAttribute("aria-expanded", String(!isOpen));
    });
    ensureBellDismissHandler();
    host.appendChild(bellLink);
    return bellLink;
  }

  function updateBellDom(payload) {
    const bellLink = ensureBellLink();
    if (!bellLink) return;

    const badge = bellLink.querySelector("[data-notification-bell-badge]");
    const statsNode = bellLink.querySelector("[data-notification-bell-stats]");
    const listNode = bellLink.querySelector("[data-notification-bell-list]");
    const emptyNode = bellLink.querySelector("[data-notification-bell-empty]");
    const updatedNode = bellLink.querySelector("[data-notification-bell-updated]");
    if (!badge || !statsNode || !listNode || !emptyNode || !updatedNode) return;

    const total = Number(payload?.total_badge || 0);
    badge.textContent = String(total);
    badge.classList.toggle("is-zero", total === 0);

    const stats = [
      { label: "Críticas", value: Number(payload?.critical_alerts || 0) },
      { label: "Pendientes", value: Number(payload?.pending_email_notifications || 0) },
      { label: "Canceladas", value: Number(payload?.canceled_email_notifications || 0) },
      { label: "Enviadas", value: Number(payload?.sent_email_notifications || 0) },
    ];
    statsNode.innerHTML = stats
      .map(
        (item) => `
          <div class="cf-bell-stat">
            <strong>${item.value}</strong>
            <span>${item.label}</span>
          </div>
        `
      )
      .join("");

    const topItems = (payload?.items || []).slice(0, 4);
    listNode.innerHTML = topItems
      .map(
        (item) => `
          <div class="cf-bell-item">
            <div class="cf-bell-item-title">
              <span>${item.numero_expediente}</span>
              <span>${bellRelativeLabel(item.days_remaining)}</span>
            </div>
            <div class="cf-bell-item-meta">${item.source_label} · ${item.tipo_proceso_nombre}</div>
          </div>
        `
      )
      .join("");
    emptyNode.hidden = topItems.length > 0;

    const generatedAt = payload?.generated_at
      ? new Date(payload.generated_at).toLocaleString("es-CO")
      : "Sin actualización";
    updatedNode.textContent = `Actualizado: ${generatedAt}`;

    const lines = [
      `Alertas activas: ${payload?.process_alert_total || 0}`,
      `Críticas: ${payload?.critical_alerts || 0}`,
      `Correos pendientes: ${payload?.pending_email_notifications || 0}`,
      `Correos cancelados: ${payload?.canceled_email_notifications || 0}`,
      `Correos enviados: ${payload?.sent_email_notifications || 0}`,
      `Correos con error: ${payload?.error_email_notifications || 0}`,
    ];
    bellLink.title = lines.join("\n");
  }

  async function refreshNotificationBell() {
    const payload = await fetchJson("/api/v1/alertas/campana");
    updateBellDom(payload);
    return payload;
  }

  async function mountNotificationBell(user) {
    if (!user) return;
    ensureBellStyles();
    promoteSidebarToTopbar();
    organizeNavigation(user);
    ensureAdminDock(user);
    ensureBrandCopy();
    removeNotificationBell();
  }

  window.controlFiscalAuth = {
    fetchJson,
    loadCurrentUser,
    login,
    logout,
    redirectToLogin,
    fillSessionSlot,
    notify,
    hasPermission,
    hasAnyPermission,
    canAccessPath,
    syncAdminVisibility,
    mountNotificationBell,
    confirmDialog,
    promptDialog,
  };
})();
