/* The login: goes to the sign-in page when the session has ended, and signs out. Load it before every other script. */
(() => {
  const send = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const res = await send(...args);
    if (res.status === 401) location.assign("/login");
    return res;
  };

  window.addEventListener("DOMContentLoaded", () => {
    document.getElementById("btn-sign-out").addEventListener("click", async () => {
      const res = await fetch("/logout", { method: "POST" });
      if (res.ok) location.assign("/login");
    });
  });
})();
