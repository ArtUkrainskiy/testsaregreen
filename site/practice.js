{
  const get = (selector) => document.querySelector(selector);
  const base = "https://github.com/ArtUkrainskiy/testsaregreen/tree/main/tracks/";
  const incidents = [];
  const tracks = new Map();
  for (const lab of catalog) {
    const [track, slug] = lab.id.split("/");
    const number = slug.split("-")[0];
    const entry = {
      ...lab,
      number,
      url: base + lab.id,
      command: `./poly start ${track}/${number}\ncd ../${lab.incident ? slug.slice(number.length + 1) : track}`,
    };
    if (lab.incident) {
      incidents.push(entry);
    } else {
      if (!tracks.has(track)) tracks.set(track, []);
      tracks.get(track).push(entry);
    }
  }

  const incident = get("#incident");
  const copy = get("#copy");
  const copyLabel = copy.textContent;

  function showSample(sample) {
    get(".timeline").hidden = !sample;
    if (!sample) return;
    get(".timeline .label").textContent = sample.title;
    const list = get(".timeline ol");
    list.replaceChildren();
    for (const [time, message] of sample.events) {
      const row = document.createElement("li");
      const stamp = document.createElement("b");
      stamp.textContent = time;
      row.append(stamp, message);
      list.append(row);
    }
    get(".alarm b").textContent = sample.result;
    get(".alarm span").textContent = sample.metric;
  }

  function showIncident() {
    const index = incident.selectedIndex;
    const lab = incidents[index];
    const card = tickets[lab.id] || {};
    get("#position").textContent = `${index + 1} / ${incidents.length}`;
    get(".ticket .label").textContent = [`Incident ${lab.number}`, card.area].filter(Boolean).join(" · ");
    get(".ticket h3").textContent = card.title || lab.title;
    const symptom = card.symptom || lab.reproduce;
    get(".symptom").textContent = symptom.charAt(0).toUpperCase() + symptom.slice(1);
    get(".goal").textContent = card.goal || lab.goal;
    get(".ticket a").href = lab.url;
    get(".ticket").dataset.art = card.art || "";
    for (const svg of document.querySelectorAll(".ticket svg")) svg.toggleAttribute("hidden", svg.id !== card.art);
    showSample(card.sample);
    get(".ticket").classList.toggle("plain", !card.art && !card.sample);
    get("#command").textContent = lab.command + "\n./poly reproduce";
    copy.textContent = copyLabel;
  }

  function move(offset) {
    incident.selectedIndex = (incident.selectedIndex + offset + incidents.length) % incidents.length;
    showIncident();
  }

  if (incidents.length) {
    // Newest tickets first. The selector stays the same size as the catalog grows.
    incidents.reverse();
    for (const lab of incidents) {
      incident.add(new Option(`${lab.number} · ${lab.title}`, lab.id));
    }
    get(".picker").hidden = false;
    get(".ticket").hidden = false;
    get("#previous").disabled = get("#next").disabled = incidents.length === 1;
    get("#previous").addEventListener("click", () => move(-1));
    get("#next").addEventListener("click", () => move(1));
    incident.addEventListener("change", showIncident);
    showIncident();
  }

  const cloned = get("#cloned");
  function updateClone() {
    get("#clone").hidden = cloned.checked;
    copy.textContent = copyLabel;
  }
  get("#controls").hidden = false;
  cloned.addEventListener("change", updateClone);
  updateClone();

  let reset;
  copy.addEventListener("click", async () => {
    const code = get(".terminal pre code");
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(code.innerText);
      copy.textContent = "Copied!";
    } catch {
      window.getSelection().selectAllChildren(code);
      copy.textContent = "Copy manually";
    }
    reset = setTimeout(() => {
      copy.textContent = copyLabel;
    }, 2500);
  });

  const track = get("#track");
  const list = get(".labs");
  const more = get("#more");
  const pageSize = 8;

  function showLabs(limit = pageSize) {
    const labs = tracks.get(track.value);
    get(".shell").textContent = labs[0].command;
    list.replaceChildren();
    for (const lab of labs.slice(0, limit)) {
      const link = document.createElement("a");
      const title = document.createElement("b");
      title.textContent = `${lab.number} ${lab.title}`;
      link.href = lab.url;
      link.append(title, `${lab.steps} ${lab.steps === 1 ? "step" : "steps"}`);
      if (lab.load) link.append(" · Load testing");
      list.append(link);
    }
    more.hidden = labs.length <= limit;
  }

  for (const name of tracks.keys()) {
    track.add(new Option(name.replaceAll("-", " "), name));
  }
  if (tracks.size) {
    get(".track-heading").hidden = false;
    track.disabled = tracks.size === 1;
    track.addEventListener("change", () => showLabs());
    more.addEventListener("click", () => {
      const count = list.childElementCount;
      showLabs(count + pageSize);
      list.children[count].focus();
    });
    showLabs();
  }

  const load = catalog.find((lab) => lab.load);
  if (load) {
    get("#load-link").href = base + load.id;
  } else {
    get("#load-link").hidden = true;
  }
}
