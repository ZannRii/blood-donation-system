(function () {
    const body = document.body;
    if (!body) return;

    const feedUrl = body.dataset.adminNotificationFeedUrl;
    if (!feedUrl) return;

    const notificationsPageUrl = body.dataset.adminNotificationsUrl || "";
    const markAllUrl = body.dataset.adminNotificationReadAllUrl || "";
    const clearAllUrl = body.dataset.adminNotificationClearAllUrl || "";
    const labels = {
        open: body.dataset.adminNotificationOpenLabel || "Open",
        read: body.dataset.adminNotificationReadLabel || "Read",
        unread: body.dataset.adminNotificationUnreadLabel || "Unread",
        markAll: body.dataset.adminNotificationMarkAllLabel || "Mark all as read",
        clearAll: body.dataset.adminNotificationClearAllLabel || "Clear all notifications",
        empty: body.dataset.adminNotificationEmptyLabel || "No notifications yet.",
        title: body.dataset.adminNotificationTitleLabel || "Notifications",
        viewAll: body.dataset.adminNotificationViewAllLabel || "View all notifications",
    };

    const menuEl = document.querySelector(".notification-menu");
    const countEl = document.querySelector("[data-admin-notification-count]");
    const listEl = document.querySelector("[data-admin-notification-list]");
    const emptyEl = document.querySelector("[data-admin-notification-empty]");
    const markAllFormEl = document.querySelector("[data-admin-notification-mark-all-form]");
    const clearAllFormEl = document.querySelector("[data-admin-notification-clear-all-form]");
    const pageTableEl = document.querySelector("[data-admin-notification-page-table]");
    const pageEmptyEl = document.querySelector("[data-admin-notification-page-empty]");
    const pageHeadEl = document.querySelector("[data-admin-notification-page-head]");
    const POLL_MS = 15000;

    function getCsrfToken() {
        const name = "csrftoken=";
        const parts = document.cookie ? document.cookie.split(";") : [];
        for (let i = 0; i < parts.length; i += 1) {
            const cookie = parts[i].trim();
            if (cookie.startsWith(name)) {
                return decodeURIComponent(cookie.substring(name.length));
            }
        }
        return "";
    }

    function escapeHtml(text) {
        return String(text || "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }

    function buildActions(item) {
        const actions = [];
        if (item.link) {
            actions.push(
                `<a class="btn btn-outline btn-small notification-open-link js-admin-notification-open-link" href="${escapeHtml(item.link)}">${escapeHtml(labels.open)}</a>`
            );
        }
        actions.push(
            `<span class="notification-state-dot ${item.is_read ? "is-read" : "is-unread"}" title="${escapeHtml(item.is_read ? labels.read : labels.unread)}"></span>`
        );
        return actions.join("");
    }

    function renderDropdown(items) {
        if (!listEl) return;
        if (!items.length) {
            listEl.innerHTML = "";
            if (emptyEl) emptyEl.classList.remove("is-hidden");
            if (clearAllFormEl) clearAllFormEl.classList.add("is-hidden");
            return;
        }
        if (emptyEl) emptyEl.classList.add("is-hidden");
        if (clearAllFormEl) clearAllFormEl.classList.remove("is-hidden");
        listEl.innerHTML = items.map((item) => `
            <li class="notification-item js-admin-notification-row ${item.is_read ? "" : "unread"}" data-admin-notification-item="${item.id}" ${item.is_read ? "" : `data-read-url="${escapeHtml(item.read_url || "")}"`}>
                <div class="notification-title">${escapeHtml(item.title)}</div>
                ${item.message ? `<div class="notification-message">${escapeHtml(item.message)}</div>` : ""}
                <div class="notification-meta">${escapeHtml(item.created_at)}</div>
                <div class="notification-actions">${buildActions(item)}</div>
            </li>
        `).join("");
    }

    function renderPage(items) {
        if (!pageTableEl || !pageHeadEl) return;
        const rows = pageTableEl.querySelectorAll("[data-admin-notification-page-row]");
        rows.forEach((row) => row.remove());

        if (!items.length) {
            pageTableEl.classList.add("is-hidden");
            if (pageEmptyEl) pageEmptyEl.classList.remove("is-hidden");
            return;
        }

        pageTableEl.classList.remove("is-hidden");
        if (pageEmptyEl) pageEmptyEl.classList.add("is-hidden");

        const fragment = document.createDocumentFragment();
        items.forEach((item) => {
            const row = document.createElement("div");
            row.className = `table-row js-admin-notification-row ${item.is_read ? "" : "notification-unread"}`;
            row.setAttribute("data-admin-notification-page-row", String(item.id));
            if (!item.is_read && item.read_url) {
                row.setAttribute("data-read-url", item.read_url);
            }
            row.innerHTML = `
                <div><strong>${escapeHtml(item.title)}</strong></div>
                <div>${escapeHtml(item.category)}</div>
                <div class="muted">${item.message ? escapeHtml(item.message) : "-"}</div>
                <div>${escapeHtml(item.created_at)}</div>
                <div class="actions">${buildActions(item)}</div>
            `;
            fragment.appendChild(row);
        });
        pageTableEl.appendChild(fragment);
    }

    function renderCount(unreadCount) {
        if (!countEl) return;
        const count = Number(unreadCount || 0);
        countEl.textContent = String(count);
        countEl.classList.toggle("is-hidden", count <= 0);
        if (markAllFormEl) {
            markAllFormEl.classList.toggle("is-hidden", count <= 0);
        }
    }

    async function loadNotifications(scope) {
        const url = new URL(feedUrl, window.location.origin);
        if (scope) url.searchParams.set("scope", scope);
        const response = await fetch(url.toString(), {
            method: "GET",
            credentials: "same-origin",
            cache: "no-store",
            headers: {
                "X-Requested-With": "XMLHttpRequest",
            },
        });
        if (!response.ok) return null;
        return response.json();
    }

    async function refreshDropdown() {
        const data = await loadNotifications("recent");
        if (!data) return;
        renderCount(data.unread_count);
        renderDropdown(data.items || []);
    }

    async function refreshPage() {
        if (!window.location.pathname.startsWith(notificationsPageUrl)) return;
        const data = await loadNotifications("all");
        if (!data) return;
        renderCount(data.unread_count);
        renderPage(data.items || []);
    }

    async function markRead(readUrl) {
        if (!readUrl) return;
        const params = new URLSearchParams();
        params.set("next", window.location.pathname + window.location.search);
        await fetch(readUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                "X-CSRFToken": getCsrfToken(),
                "X-Requested-With": "XMLHttpRequest",
            },
            body: params.toString(),
        });
    }

    async function markAllRead() {
        if (!markAllUrl) return;
        const params = new URLSearchParams();
        params.set("next", window.location.pathname + window.location.search);
        await fetch(markAllUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                "X-CSRFToken": getCsrfToken(),
                "X-Requested-With": "XMLHttpRequest",
            },
            body: params.toString(),
        });
    }

    async function clearAllNotifications() {
        if (!clearAllUrl) return;
        const params = new URLSearchParams();
        params.set("next", window.location.pathname + window.location.search);
        await fetch(clearAllUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                "X-CSRFToken": getCsrfToken(),
                "X-Requested-With": "XMLHttpRequest",
            },
            body: params.toString(),
        });
    }

    document.addEventListener("click", async (event) => {
        if (menuEl && menuEl.open && !event.target.closest(".notification-menu")) {
            menuEl.open = false;
        }

        const openLink = event.target.closest(".js-admin-notification-open-link");
        if (openLink) {
            return;
        }

        const row = event.target.closest(".js-admin-notification-row");
        if (row) {
            if (event.target.closest("a,button,form,input,select,textarea,label")) {
                return;
            }
            const readUrl = row.dataset.readUrl || "";
            if (!readUrl) return;
            event.preventDefault();
            await markRead(readUrl);
            await refreshDropdown();
            await refreshPage();
            return;
        }
    });

    document.addEventListener("submit", async (event) => {
        const markAllForm = event.target.closest("[data-admin-notification-mark-all-form]");
        if (markAllForm) {
            event.preventDefault();
            await markAllRead();
            await refreshDropdown();
            await refreshPage();
            return;
        }

        const clearAllForm = event.target.closest("[data-admin-notification-clear-all-form]");
        if (clearAllForm) {
            event.preventDefault();
            await clearAllNotifications();
            await refreshDropdown();
            await refreshPage();
        }
    });

    refreshDropdown();
    refreshPage();
    window.setInterval(() => {
        refreshDropdown();
        refreshPage();
    }, POLL_MS);
})();
