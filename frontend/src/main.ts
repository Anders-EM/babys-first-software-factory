const status = document.querySelector<HTMLSpanElement>("#api-status");

if (status) {
  fetch("/api/health")
    .then((response) => {
      if (!response.ok) {
        throw new Error(`Request failed (${response.status})`);
      }
      return response.json() as Promise<{ status: string }>;
    })
    .then((health) => {
      status.textContent = health.status;
    })
    .catch(() => {
      status.textContent = "Unavailable";
    });
}
