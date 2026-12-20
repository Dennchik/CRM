import AnchorScroller from "./modules/AnchorScroller.js";

// Плавная прокрутка с учётом высоты верхней панели.
new AnchorScroller({
  onCloseSidebar: (sidebar) => sidebar?.classList.remove("open"),
  onCloseButton: (button) => {
    button?.classList.remove("_open");
    button?.setAttribute("aria-expanded", "false");
    button?.setAttribute("aria-label", "Открыть меню");
  },
});

(() => {
  const sidebar = document.querySelector("[data-sidebar]");
  const toggle = document.querySelector("[data-menu-toggle]");

  if (sidebar && toggle) {
    toggle.addEventListener("click", () => {
      const opened = sidebar.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(opened));
      toggle.setAttribute(
        "aria-label",
        opened ? "Закрыть меню" : "Открыть меню",
      );
    });

    sidebar.querySelectorAll("[data-sidebar-link]").forEach((link) => {
      link.addEventListener("click", () => {
        sidebar.classList.remove("open");
        toggle.setAttribute("aria-expanded", "false");
      });
    });
  }

  const toc = document.querySelector("[data-article-toc]");
  const sections = document.querySelectorAll("[data-article-section]");

  if (!toc || !sections.length) return;

  sections.forEach((section) => {
    const heading = section.querySelector("[data-article-heading]");
    if (!heading) return;

    const link = document.createElement("a");
    link.className = "article-toc-link anchor-link";
    link.dataset.anchorLink = "";
    link.dataset.tocLink = "";
    link.href = `#${section.dataset.anchor}`;
    link.textContent = heading.textContent.replace(/^\d+\.\s*/, "").trim();
    toc.append(link);
  });

  const links = [...toc.querySelectorAll("[data-toc-link]")];
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        links.forEach((link) => {
          link.classList.toggle("active", link.hash === `#${entry.target.dataset.anchor}`);
        });
      });
    },
    { rootMargin: "-18% 0px -72% 0px" },
  );

  sections.forEach((section) => observer.observe(section));
})();
