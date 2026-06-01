const currency = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const timeFormat = new Intl.DateTimeFormat("en-IN", {
  hour: "2-digit",
  minute: "2-digit",
});

const activeTable = document.querySelector("#active-table");
const receipt = document.querySelector("#receipt");
const toast = document.querySelector("#toast");

document.querySelector("#check-in-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form));
  const result = await sendJson("/api/check-in", payload);
  if (!result.ok) return showToast(result.error, true);

  form.reset();
  form.querySelector("[name='vehicle_type'][value='two_wheeler']").checked = true;
  showToast(`${result.data.message} Slot ${result.data.slot_number}`);
  await refresh();
});

document.querySelector("#check-out-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form));
  const result = await sendJson("/api/check-out", payload);
  if (!result.ok) return showToast(result.error, true);

  form.reset();
  renderReceipt(result.data.receipt);
  showToast(result.data.message);
  await refresh();
});

document.querySelector("#refresh-button").addEventListener("click", refresh);

async function sendJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  return response.ok ? { ok: true, data } : { ok: false, error: data.error };
}

async function refresh() {
  const [summaryResponse, vehiclesResponse] = await Promise.all([
    fetch("/api/summary"),
    fetch("/api/vehicles"),
  ]);
  renderSummary(await summaryResponse.json());
  renderVehicles(await vehiclesResponse.json());
}

function renderSummary(summary) {
  const vehicleTypes = summary.vehicle_types;
  document.querySelector("#active-total").textContent = summary.active_total;
  document.querySelector("#two-wheeler-slots").textContent =
    `${vehicleTypes.two_wheeler.available}/${vehicleTypes.two_wheeler.capacity}`;
  document.querySelector("#four-wheeler-slots").textContent =
    `${vehicleTypes.four_wheeler.available}/${vehicleTypes.four_wheeler.capacity}`;
  document.querySelector("#revenue").textContent = currency.format(summary.revenue);
}

function renderVehicles(vehicles) {
  if (!vehicles.length) {
    activeTable.innerHTML =
      '<tr class="empty-row"><td colspan="5">No vehicles are parked right now.</td></tr>';
    return;
  }

  activeTable.innerHTML = vehicles
    .map(
      (vehicle) => `
        <tr>
          <td data-label="Vehicle">${escapeHtml(vehicle.plate_number)}</td>
          <td data-label="Type">${vehicle.vehicle_label}</td>
          <td data-label="Slot">${vehicle.slot_number}</td>
          <td data-label="Owner">${escapeHtml(vehicle.owner_name || "-")}</td>
          <td data-label="Parked">${formatDuration(vehicle.parked_minutes)}</td>
        </tr>
      `
    )
    .join("");
}

function renderReceipt(data) {
  receipt.hidden = false;
  receipt.innerHTML = `
    <strong>${escapeHtml(data.plate_number)}</strong><br>
    Slot ${data.slot_number} · ${data.vehicle_label}<br>
    Duration ${formatDuration(data.duration_minutes)}<br>
    Chargeable hours ${data.chargeable_hours}<br>
    Amount ${currency.format(data.amount)}
  `;
}

function formatDuration(minutes) {
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours} hr ${rest} min` : `${hours} hr`;
}

function showToast(message, isError = false) {
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("show");
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove("show"), 2800);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => {
    const entities = {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#039;",
    };
    return entities[character];
  });
}

function tickClock() {
  document.querySelector("#clock").textContent = timeFormat.format(new Date());
}

tickClock();
refresh();
setInterval(tickClock, 1000);
setInterval(refresh, 30000);
