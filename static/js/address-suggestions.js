(() => {
  const field = document.querySelector("[data-address-source]");
  const input = field.querySelector("textarea");
  const list = field.querySelector("[data-address-options]");
  const method = input.form.querySelector("[data-order-fulfillment]");
  let directoryPromise;

  const normalize = (value) => value.toLocaleLowerCase("ru").replaceAll("ё", "е").trim();

  function suggestions(directory, value) {
    const parts = value.split(",").map((part) => part.trim());
    const tail = normalize(parts.at(-1));
    if (tail.length < 2 || parts.length > 3) return [];
    const possibleStreet = tail.replace(/^(?:ул\.?|улица|пер\.?|переулок|проспект)\s+/, "");
    const hasMurom = parts.slice(0, -1).some((part) => /^(?:г\.?\s+)?муром$/.test(normalize(part)));
    const streets = (hasMurom || parts.length === 1) && possibleStreet.length >= 2
      ? directory.muromStreets.filter(([name, type]) =>
          normalize(name).startsWith(possibleStreet) || normalize(`${type} ${name}`).startsWith(tail))
        .map(([name, type]) => `Владимирская область, Муром, ${type} ${name}`)
      : [];
    if (hasMurom) return streets.slice(0, 7);
    if (parts.length > 2) return [];

    const regionName = (label) => normalize(label).replace(/^(?:респ(?:ублика)?\.?|г\.?|ао)\s+/, "");
    const matchStart = (label) => normalize(label).startsWith(tail);
    const regionFilter = parts.length === 2 ? normalize(parts[0]) : "";
    const cities = directory.cities.filter(([city, region]) => matchStart(city) &&
      (!regionFilter || normalize(region).startsWith(regionFilter) || regionName(region).startsWith(regionFilter)))
      .map(([city, region]) => normalize(region) === normalize(city) || normalize(region) === `г ${normalize(city)}`
        ? city : `${region}, ${city}`);
    const regions = regionFilter ? [] : directory.regions.filter((region) =>
      matchStart(region) || regionName(region).startsWith(tail));
    return [...new Set([...regions, ...cities, ...streets])].slice(0, 7);
  }

  function close() {
    list.hidden = true;
    list.replaceChildren();
  }

  function select(value) {
    input.value = `${value}, `;
    close();
    input.focus();
  }

  input.addEventListener("input", async () => {
    const value = input.value;
    close();
    if (normalize(value).length < 2) return;
    try {
      directoryPromise ??= fetch(field.dataset.addressSource).then((response) => {
        if (!response.ok) throw new Error("Address directory unavailable");
        return response.json();
      });
      const directory = await directoryPromise;
      if (value !== input.value || document.activeElement !== input || input.disabled) return;
      for (const address of suggestions(directory, value)) {
        const option = document.createElement("button");
        option.type = "button";
        option.className = "list-group-item list-group-item-action py-2";
        option.textContent = address;
        option.addEventListener("click", () => select(address));
        list.append(option);
      }
      list.hidden = !list.firstElementChild;
    } catch {
      directoryPromise = null;
    }
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") close();
    if (event.key === "ArrowDown" && !list.hidden) {
      event.preventDefault();
      list.firstElementChild?.focus();
    }
  });
  field.addEventListener("focusout", (event) => {
    if (!field.contains(event.relatedTarget)) close();
  });
  list.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      close();
      input.focus();
    }
  });
  method.addEventListener("change", close);
})();
