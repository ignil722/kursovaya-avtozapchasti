(() => {
  "use strict";
  document.querySelectorAll(".needs-validation").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      }
      form.classList.add("was-validated");
    });
  });
  document.querySelectorAll("[data-confirm]").forEach((element) => {
    element.addEventListener("click", (event) => {
      if (!window.confirm(element.dataset.confirm)) event.preventDefault();
    });
  });
  const cardInput = document.querySelector("input[name='card_number']");
  if (cardInput) {
    cardInput.addEventListener("input", () => {
      const digits = cardInput.value.replace(/\D/g, "").slice(0, 16);
      cardInput.value = digits.replace(/(.{4})/g, "$1 ").trim();
    });
  }

  const shopForms = (root, action) =>
    [...root.querySelectorAll("form[data-shop-action]")].filter((form) => form.getAttribute("action") === action);
  const pageKey = (url) => new URL(url).pathname + new URL(url).search;
  const shopMessages = document.querySelector("#shop-messages");
  let shopQueue = Promise.resolve();

  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form[data-shop-action]");
    if (!form || event.defaultPrevented) return;
    event.preventDefault();
    if (form.dataset.pending) return;

    const action = form.getAttribute("action");
    const body = new FormData(form);
    const page = pageKey(window.location.href);
    const button = form.querySelector("button");
    form.dataset.pending = "true";
    button.disabled = true;

    shopQueue = shopQueue.then(async () => {
      try {
        const response = await fetch(form.action, { method: "POST", body });
        if (!response.ok) throw new Error(`Shop request failed: ${response.status}`);
        if (pageKey(response.url) !== page) {
          window.location.assign(response.url);
          return;
        }

        const nextPage = new DOMParser().parseFromString(await response.text(), "text/html");
        const nextCount = nextPage.querySelector("[data-cart-count]");
        if (nextCount) {
          document.querySelectorAll("[data-cart-count]").forEach((count) => {
            count.textContent = nextCount.textContent;
          });
        }
        shopMessages.replaceChildren(...nextPage.querySelector("#shop-messages").children);
        if (form.dataset.shopAction !== "favorite" || pageKey(window.location.href) !== page) return;

        const nextButton = shopForms(nextPage, action)[0]?.querySelector("button");
        if (nextButton) {
          shopForms(document, action).forEach((currentForm) => {
            const currentButton = currentForm.querySelector("button");
            currentButton.className = nextButton.className;
            currentButton.setAttribute("aria-pressed", nextButton.getAttribute("aria-pressed"));
            currentButton.replaceChildren(...nextButton.cloneNode(true).childNodes);
          });
        } else {
          const item = form.closest("[data-wishlist-item]");
          const nextItems = nextPage.querySelector("#wishlist-items");
          if (!item || !nextItems) return;
          const items = item.closest("#wishlist-items");
          if (nextItems.querySelector("[data-wishlist-item]")) item.remove();
          else items.replaceChildren(...nextItems.children);
        }
      } catch {
        const alert = document.createElement("div");
        alert.className = "alert alert-danger shadow-sm";
        alert.setAttribute("role", "alert");
        alert.textContent = "Не удалось обновить страницу. Проверьте корзину или избранное перед повтором.";
        shopMessages.replaceChildren(alert);
      } finally {
        delete form.dataset.pending;
        button.disabled = false;
      }
    });
  });

  let catalogRequest = null;
  const replaceCatalog = async (targetUrl, { pushHistory = true, scrollY = window.scrollY } = {}) => {
    const currentCatalog = document.querySelector("#catalog");
    if (!currentCatalog) {
      window.location.assign(targetUrl);
      return;
    }

    if (catalogRequest) catalogRequest.abort();
    const request = new AbortController();
    catalogRequest = request;
    currentCatalog.classList.add("is-loading");

    try {
      const response = await fetch(targetUrl, {
        headers: { "X-Requested-With": "XMLHttpRequest" },
        signal: request.signal,
      });
      if (!response.ok) throw new Error(`Catalog request failed: ${response.status}`);

      const nextDocument = new DOMParser().parseFromString(await response.text(), "text/html");
      const nextCatalog = nextDocument.querySelector("#catalog");
      if (!nextCatalog) throw new Error("Catalog section is missing in the response");

      const pillsScroll = currentCatalog.querySelector(".category-pills")?.scrollLeft || 0;
      if (pushHistory) {
        history.replaceState({ catalog: true, scrollY }, "", window.location.href);
        history.pushState({ catalog: true, scrollY }, "", targetUrl);
      }
      document.title = nextDocument.title;
      currentCatalog.replaceWith(nextCatalog);
      const nextPills = nextCatalog.querySelector(".category-pills");
      if (nextPills) nextPills.scrollLeft = pillsScroll;
      window.scrollTo(0, scrollY);
    } catch (error) {
      if (error.name !== "AbortError") window.location.assign(targetUrl);
    } finally {
      if (catalogRequest === request) catalogRequest = null;
    }
  };

  if (document.querySelector("#catalog")) {
    history.replaceState({ catalog: true, scrollY: window.scrollY }, "", window.location.href);
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-catalog-navigation]");
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    replaceCatalog(link.href);
  });

  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form[data-catalog-form]");
    if (!form || !form.checkValidity()) return;
    event.preventDefault();
    const targetUrl = new URL(form.action, window.location.href);
    targetUrl.search = new URLSearchParams(new FormData(form)).toString();
    targetUrl.hash = "catalog";
    replaceCatalog(targetUrl.toString());
  });

  window.addEventListener("popstate", (event) => {
    if (event.state?.catalog && document.querySelector("#catalog")) {
      replaceCatalog(window.location.href, { pushHistory: false, scrollY: event.state.scrollY || 0 });
    }
  });
})();
document.querySelector("a[data-auto-download-receipt]")?.click();

const fulfillmentSelect = document.querySelector("[data-order-fulfillment]");
if (fulfillmentSelect) {
  const form = fulfillmentSelect.form;
  const address = form.querySelector("[data-order-delivery-address]");
  const addressInput = address.querySelector("textarea");
  const house = form.elements.house;
  const apartment = form.elements.apartment;
  const privateHouse = form.elements.private_house;
  const pickupNote = form.querySelector("[data-order-pickup-note]");
  const incompleteAddress = form.querySelector("[data-incomplete-address]");
  const updateFulfillment = () => {
    const pickup = fulfillmentSelect.value === "pickup";
    address.hidden = pickup;
    addressInput.disabled = pickup;
    addressInput.required = !pickup;
    house.disabled = pickup;
    house.required = !pickup;
    apartment.disabled = pickup || privateHouse.checked;
    apartment.required = !apartment.disabled;
    privateHouse.disabled = pickup;
    pickupNote.hidden = !pickup;
    if (form.checkValidity()) incompleteAddress.hidden = true;
  };
  fulfillmentSelect.addEventListener("change", updateFulfillment);
  privateHouse.addEventListener("change", updateFulfillment);
  form.addEventListener("input", () => {
    if (form.checkValidity()) incompleteAddress.hidden = true;
  });
  form.addEventListener("submit", (event) => {
    incompleteAddress.hidden = !event.defaultPrevented;
    if (!incompleteAddress.hidden) form.querySelector(":invalid")?.focus();
  });
  updateFulfillment();
}
