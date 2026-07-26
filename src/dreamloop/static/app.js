(() => {
  const root = document.documentElement;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const revealTargets = [...document.querySelectorAll("[data-reveal]")];
  const formatter = new Intl.NumberFormat(root.lang || "en");
  const duration = Number.parseFloat(getComputedStyle(root).getPropertyValue("--dur-l")) || 720;

  const animateCount = (node) => {
    if (node.dataset.counted === "true") return;
    node.dataset.counted = "true";
    const target = Number(node.dataset.count);
    if (!Number.isFinite(target) || reduceMotion) {
      if (Number.isFinite(target)) node.textContent = formatter.format(target);
      return;
    }

    const started = performance.now();
    const frame = (now) => {
      const progress = Math.min((now - started) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      node.textContent = formatter.format(Math.round(target * eased));
      if (progress < 1) window.requestAnimationFrame(frame);
    };
    window.requestAnimationFrame(frame);
  };

  const show = (node) => {
    node.classList.add("is-visible");
    node.querySelectorAll("[data-count]").forEach(animateCount);
  };

  root.classList.add("fx-ready");
  if (reduceMotion || !("IntersectionObserver" in window)) {
    revealTargets.forEach(show);
  } else {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          show(entry.target);
          observer.unobserve(entry.target);
        });
      },
      { rootMargin: "0px 0px -8%", threshold: 0.08 },
    );
    revealTargets.forEach((node) => observer.observe(node));
  }

  document.querySelectorAll("[data-count]").forEach((node) => {
    if (!node.closest("[data-reveal]")) animateCount(node);
  });

  const loadingForms = [...document.querySelectorAll("[data-loading-form]")];
  const setLoading = (form, loading) => {
    form.classList.toggle("is-loading", loading);
    if (loading) form.setAttribute("aria-busy", "true");
    else form.removeAttribute("aria-busy");
    form.querySelectorAll("button[type='submit']").forEach((button) => {
      button.disabled = loading;
    });
    const button = form.querySelector("[data-loading-button]");
    if (!button || !form.dataset.loadingText) return;
    if (loading) {
      if (!button.dataset.idleText) button.dataset.idleText = button.textContent;
      button.textContent = form.dataset.loadingText;
    } else if (button.dataset.idleText) {
      button.textContent = button.dataset.idleText;
    }
  };

  loadingForms.forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (event.submitter?.hasAttribute("data-loading-skip")) return;
      setLoading(form, true);
    });
  });

  // bfcache restores the loading state frozen at submit time; reset it.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) loadingForms.forEach((form) => setLoading(form, false));
  });
})();
