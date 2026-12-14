(() => {
  const eyeOpen = `
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M2.3 12s3.5-6 9.7-6 9.7 6 9.7 6-3.5 6-9.7 6-9.7-6-9.7-6Z"></path>
      <circle cx="12" cy="12" r="2.7"></circle>
    </svg>`;
  const eyeClosed = `
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3 3l18 18M10.6 6.1A10.8 10.8 0 0 1 12 6c6.2 0 9.7 6 9.7 6a16.3 16.3 0 0 1-3.1 3.8M6.1 6.1C3.6 8 2.3 12 2.3 12s3.5 6 9.7 6c1.4 0 2.7-.3 3.8-.8M9.9 9.9a3 3 0 0 0 4.2 4.2"></path>
    </svg>`;

  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    const input = document.getElementById(button.dataset.passwordToggle);
    if (!input) return;
    button.innerHTML = eyeOpen;
    button.addEventListener("click", () => {
      const mostrar = input.type === "password";
      input.type = mostrar ? "text" : "password";
      button.innerHTML = mostrar ? eyeClosed : eyeOpen;
      const campo = button.getAttribute("aria-label") || "Mostrar senha";
      const descricao = mostrar
        ? campo.replace(/^Mostrar/i, "Ocultar")
        : campo.replace(/^Ocultar/i, "Mostrar");
      button.setAttribute("aria-label", descricao);
      button.title = descricao;
      button.setAttribute("aria-pressed", String(mostrar));
      input.focus({ preventScroll: true });
    });
  });
})();
