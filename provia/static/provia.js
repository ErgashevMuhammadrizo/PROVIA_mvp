const roleInputs = document.querySelectorAll('input[name="role"]');
if (roleInputs.length) {
  const showRole = () => {
    const chosen = [...roleInputs].find(input => input.checked || input.type === "hidden")?.value;
    document.querySelectorAll("[data-role-fields]").forEach(group => {
      const active = group.dataset.roleFields === chosen;
      group.hidden = !active;
      group.disabled = !active;
    });
  };
  roleInputs.forEach(input => input.addEventListener("change", showRole));
  showRole();
}

document.querySelectorAll("[data-language-menu]").forEach(menu => {
  document.addEventListener("click", event => {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
  menu.addEventListener("keydown", event => {
    if (event.key === "Escape" && menu.open) {
      menu.open = false;
      menu.querySelector("summary").focus();
    }
  });
});

document.querySelectorAll("[data-menu]").forEach(button => {
  const menu = document.getElementById(button.dataset.menu);
  function setMenu(open) {
    menu.classList.toggle("open", open);
    button.setAttribute("aria-expanded", String(open));
  }
  button.addEventListener("click", () => setMenu(!menu.classList.contains("open")));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && menu.classList.contains("open")) {
      setMenu(false);
      button.focus();
    }
  });
});

function watch(url, handle) {
  async function check() {
    let again = true;
    try {
      const response = await fetch(url, {headers: {"Accept": "application/json"}, cache: "no-store"});
      if (response.ok && response.headers.get("Content-Type")?.includes("application/json")) {
        again = handle(await response.json());
      }
    } catch (error) {
      // A temporary network interruption should not reset the page or job.
    }
    if (again) window.setTimeout(check, 2600);
  }
  window.setTimeout(check, 900);
}

const accessForm = document.querySelector("[data-access-poll]");
if (accessForm) {
  watch(accessForm.dataset.accessPoll, payload => {
    if (payload.state === "verified") {
      accessForm.requestSubmit();
      return false;
    }
    if (payload.state === "expired") {
      document.getElementById("access-state").textContent = accessForm.dataset.expired;
      accessForm.querySelector("button").disabled = true;
      return false;
    }
    return true;
  });
}

const job = document.querySelector("[data-job-poll]");
if (job) {
  watch(job.dataset.jobPoll, payload => {
    if (["ready", "failed", "cancelled"].includes(payload.state)) {
      window.location.reload();
      return false;
    }
    document.getElementById("job-progress").value = payload.progress;
    document.getElementById("job-percent").textContent = payload.progress + "%";
    document.getElementById("job-label").textContent = payload.label;
    return true;
  });
}

const order = document.querySelector("[data-order-poll]");
if (order && ["new", "review"].includes(order.dataset.orderState)) {
  watch(order.dataset.orderPoll, payload => {
    if (payload.state !== order.dataset.orderState) {
      window.location.reload();
      return false;
    }
    return true;
  });
}

document.querySelectorAll("[data-crossword]").forEach(puzzle => {
  const cells = [...puzzle.querySelectorAll("[data-letter]")];
  cells.forEach(cell => cell.addEventListener("input", () => {
    cell.value = cell.value.toUpperCase().slice(0, 1);
    cell.classList.remove("match", "mismatch");
  }));
  puzzle.querySelector("[data-crossword-check]").addEventListener("click", () => {
    let score = 0;
    for (const cell of cells) {
      const correct = cell.value === cell.dataset.letter;
      score += Number(correct);
      cell.classList.toggle("match", correct);
      cell.classList.toggle("mismatch", Boolean(cell.value) && !correct);
    }
    puzzle.querySelector("[data-crossword-result]").textContent = score + " / " + cells.length;
  });
});

const commandPalette = document.querySelector("[data-command-palette]");
if (commandPalette) {
  const openPalette = () => {
    if (commandPalette.open) return;
    commandPalette.showModal();
    commandPalette.querySelector('input[type="search"]').focus();
  };
  document.querySelector("[data-open-command]").addEventListener("click", openPalette);
  document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (commandPalette.open) commandPalette.close();
      else openPalette();
    }
  });
}
