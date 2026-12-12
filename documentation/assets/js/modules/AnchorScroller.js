/**
 * AnchorScroller
 *
 * Делегированно обрабатывает все якорные ссылки, включая ссылки,
 * которые создаются динамически после инициализации модуля.
 * Плавная прокрутка учитывает высоту .offset-header.
 */
export default class AnchorScroller {
  constructor(params = {}) {
    this.headerSelector = params.headerSelector ?? ".offset-header";
    this.selector = params.selector ?? ".anchor-link";
    this.onCloseSidebar = params.onCloseSidebar ?? null;
    this.onCloseButton = params.onCloseButton ?? null;
    this.sidebarSelector =
      params.sidebarSelector ?? ".sidebar, .mobile-menu, [data-sidebar]";

    this.init();
  }

  getOffset() {
    const header = document.querySelector(this.headerSelector);

    if (!header) return 0;

    const styles = window.getComputedStyle(header);
    const isVisible = styles.display !== "none" && styles.visibility !== "hidden";

    return isVisible ? header.getBoundingClientRect().height : 0;
  }

  scrollToTarget(target) {
    if (!target) return;

    const offset = this.getOffset();
    const targetTop =
      target.getBoundingClientRect().top + window.scrollY - offset - 12;

    const reduceMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;

    window.scrollTo({
      top: Math.max(0, targetTop),
      behavior: reduceMotion ? "auto" : "smooth",
    });
  }

  init() {
    document.addEventListener("click", (event) => {
      const link = event.target.closest(this.selector);

      if (!link) return;

      const href = link.getAttribute("href");

      if (!href || !href.startsWith("#") || href === "#") return;

      const targetId = decodeURIComponent(href.slice(1));
      const target = document.getElementById(targetId);

      if (!target) return;

      event.preventDefault();

      this.scrollToTarget(target);
      this.closeSidebars();

      if (window.location.hash !== href) {
        window.history.replaceState(null, "", href);
      }
    });
  }

  closeSidebars() {
    const sidebar = document.querySelector(this.sidebarSelector);
    const closeButton = document.querySelector(
      ".sidebar-close, .burger-button, [data-close-sidebar]",
    );

    if (this.onCloseSidebar && sidebar) {
      this.onCloseSidebar(sidebar);
    }

    if (this.onCloseButton && closeButton) {
      this.onCloseButton(closeButton);
    }
  }
}
