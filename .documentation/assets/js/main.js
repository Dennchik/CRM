import AnchorScroller from "./modules/AnchorScroller.js";

// Плавная прокрутка с учётом высоты верхней панели.
new AnchorScroller({
  headerSelector: ".offset-header",
  selector: ".anchor-link",
  onCloseSidebar: (sidebar) => sidebar?.classList.remove("open"),
  onCloseButton: (button) => button?.classList.remove("_open"),
});

(() => {
  const sidebar = document.getElementById("sidebar");
  const toggle = document.getElementById("menuToggle");

  if (sidebar && toggle) {
    toggle.addEventListener("click", () => {
      const opened = sidebar.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(opened));
      toggle.setAttribute(
        "aria-label",
        opened ? "Закрыть меню" : "Открыть меню",
      );
    });

    sidebar.querySelectorAll(".nav-link").forEach((link) => {
      link.addEventListener("click", () => {
        sidebar.classList.remove("open");
        toggle.setAttribute("aria-expanded", "false");
      });
    });
  }

  const toc = document.getElementById("articleToc");
  const sections = document.querySelectorAll(".article-content > section[id]");

  if (!toc || !sections.length) return;

  sections.forEach((section) => {
    const heading = section.querySelector("h2");
    if (!heading) return;

    const link = document.createElement("a");
    link.className = "article-toc-link anchor-link";
    link.href = `#${section.id}`;
    link.textContent = heading.textContent.replace(/^\d+\.\s*/, "").trim();
    toc.append(link);
  });

  const links = [...toc.querySelectorAll("a")];
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        links.forEach((link) => {
          link.classList.toggle("active", link.hash === `#${entry.target.id}`);
        });
      });
    },
    { rootMargin: "-18% 0px -72% 0px" },
  );

  sections.forEach((section) => observer.observe(section));
})();
