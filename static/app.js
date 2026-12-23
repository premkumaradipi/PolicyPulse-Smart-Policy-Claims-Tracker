document.querySelector(".nav-toggle")?.addEventListener("click", () => {
  document.querySelector(".nav-links")?.classList.toggle("open");
});

document.querySelectorAll("[data-open]").forEach(button => {
  button.addEventListener("click", () => document.getElementById(button.dataset.open)?.showModal());
});

document.querySelectorAll("[data-close]").forEach(button => {
  button.addEventListener("click", () => button.closest("dialog")?.close());
});

document.querySelectorAll("dialog").forEach(dialog => {
  dialog.addEventListener("click", event => {
    if (event.target === dialog) dialog.close();
  });
});

document.querySelectorAll("[data-edit-policy]").forEach(button => {
  button.addEventListener("click", () => {
    const policy = JSON.parse(button.dataset.editPolicy);
    document.getElementById("edit-policy-id").value = policy.id;
    const container = document.getElementById("edit-fields");
    container.innerHTML = `
      <label>Policy name<input name="policy_name" value="${escapeHtml(policy.policy_name)}" required></label>
      <label>Category<select name="category">${["Health Insurance","Life Insurance","Vehicle Insurance","Travel Insurance"].map(v => `<option ${v===policy.category?"selected":""}>${v}</option>`).join("")}</select></label>
      <label>Description<textarea name="description" required>${escapeHtml(policy.description)}</textarea></label>
      <div class="form-grid">
        <label>Premium amount<input type="number" name="premium_amount" min="0" step="0.01" value="${policy.premium_amount}" required></label>
        <label>Coverage amount<input type="number" name="coverage_amount" min="0.01" step="0.01" value="${policy.coverage_amount}" required></label>
        <label>Duration (days)<input type="number" name="duration" min="1" value="${policy.duration}" required></label>
        <label>Status<select name="status"><option ${policy.status==="Active"?"selected":""}>Active</option><option ${policy.status==="Inactive"?"selected":""}>Inactive</option></select></label>
      </div>`;
    document.getElementById("policy-edit").showModal();
  });
});

document.querySelectorAll("[data-review]").forEach(button => {
  button.addEventListener("click", () => {
    const claim = JSON.parse(button.dataset.review);
    document.getElementById("review-claim-id").value = claim.id;
    document.getElementById("review-details").innerHTML = `<p><strong>${escapeHtml(claim.full_name)}</strong> is claiming $${Number(claim.claim_amount).toLocaleString()} for ${escapeHtml(claim.policy_name)}.</p><p>${escapeHtml(claim.description)}</p>${claim.document_path ? `<p><a href="/uploads/${encodeURIComponent(claim.document_path)}" target="_blank">View supporting document</a></p>` : ""}`;
    const status = document.querySelector("#claim-review select[name=status]");
    status.value = claim.claim_status;
    document.querySelector("#claim-review textarea[name=rejection_reason]").value = claim.rejection_reason || "";
    document.getElementById("claim-review").showModal();
  });
});

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value == null ? "" : value;
  return div.innerHTML;
}
