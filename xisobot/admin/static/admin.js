"use strict";
const $ = (id) => document.getElementById(id);

// The edit page shows the message while it is being written.
const form = $("edit");
if (form) {
  const { text, photo, button_text: label, remove_photo: remove } = form.elements;
  const image = $("preview-photo"), saved = image.getAttribute("src");
  let picked = null;
  const show = () => {
    $("preview-text").textContent = text.value;
    $("preview-link").textContent = label.value;
    $("preview-link").hidden = !label.value;
    const source = picked || (saved && !(remove && remove.checked) ? saved : null);
    image.hidden = !source;
    if (source) image.src = source;
    const limit = source ? 1024 : 4096;
    $("count").textContent = `${text.value.length} / ${limit}`;
    $("preview-empty").hidden = Boolean(text.value || source);
  };
  photo.addEventListener("change", () => {
    if (picked) URL.revokeObjectURL(picked);
    picked = photo.files[0] ? URL.createObjectURL(photo.files[0]) : null;
    show();
  });
  form.addEventListener("input", show);
  show();
}

for (const opener of document.querySelectorAll("[data-dialog]")) {
  opener.addEventListener("click", () => $(opener.dataset.dialog).showModal());
}
for (const closer of document.querySelectorAll("[data-close]")) {
  closer.addEventListener("click", () => closer.closest("dialog").close());
}
const later = $("later");
if (later) {
  const time = $("send_at"), go = $("go"), now = go.textContent;
  const change = () => {
    $("when").hidden = !later.checked;
    time.disabled = !later.checked;
    time.required = later.checked;
    go.textContent = later.checked ? "Rejalashtirish" : now;
  };
  later.addEventListener("change", change);
  change();
}

// Follow a broadcast that is on its way; reload once its status changes.
const live = $("progress");
if (live) {
  const timer = setInterval(async () => {
    try {
      const response = await fetch(live.dataset.url);
      if (!response.ok) return;
      const n = await response.json();
      if (n.status !== live.dataset.status) { clearInterval(timer); location.reload(); return; }
      for (const key of ["sent", "blocked", "failed", "waiting"]) if ($(`n-${key}`)) $(`n-${key}`).textContent = n[key];
      if ($("meter")) $("meter").style.width = `${n.percent}%`;
    } catch { /* the next round tries again */ }
  }, 2000);
}
