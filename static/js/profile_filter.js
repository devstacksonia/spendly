// profile_filter.js - preset chips and linked date limits for the profile filter.
(function () {
    'use strict';

    var form = document.querySelector('form.profile-filter');
    if (!form) return;

    var dateFrom = form.elements.namedItem('date_from');
    var dateTo = form.elements.namedItem('date_to');
    var chipGroup = form.querySelector('.profile-filter-chips');
    var chips = form.querySelectorAll('[data-preset]');

    function pad(n) {
        return n < 10 ? '0' + n : String(n);
    }

    // Local calendar date as YYYY-MM-DD, built from local getters (UTC conversion would shift the day).
    function toIso(d) {
        return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
    }

    // Returns [start, end] for a preset, both as local Date objects.
    // "30d" is the last 30 calendar days including today (today - 29 .. today).
    function presetRange(name) {
        var now = new Date();
        var today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
        if (name === 'month') {
            return [new Date(today.getFullYear(), today.getMonth(), 1), today];
        }
        if (name === '30d') {
            return [new Date(today.getFullYear(), today.getMonth(), today.getDate() - 29), today];
        }
        if (name === 'year') {
            return [new Date(today.getFullYear(), 0, 1), today];
        }
        return null;
    }

    function linkLimits() {
        if (!dateFrom || !dateTo) return;
        dateTo.min = dateFrom.value || '';
        dateFrom.max = dateTo.value || '';
    }

    function markActiveChip() {
        if (!dateFrom || !dateTo) return;
        chips.forEach(function (chip) {
            var range = presetRange(chip.getAttribute('data-preset'));
            var active = !!range
                && dateFrom.value === toIso(range[0])
                && dateTo.value === toIso(range[1]);
            chip.classList.toggle('is-active', active);
            chip.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
    }

    function submitForm() {
        if (typeof form.requestSubmit === 'function') {
            form.requestSubmit();
        } else {
            form.submit();
        }
    }

    if (chipGroup && dateFrom && dateTo) {
        chipGroup.hidden = false;
    }

    chips.forEach(function (chip) {
        chip.addEventListener('click', function () {
            var range = presetRange(chip.getAttribute('data-preset'));
            if (!range || !dateFrom || !dateTo) return;
            dateFrom.value = toIso(range[0]);
            dateTo.value = toIso(range[1]);
            linkLimits();
            submitForm();
        });
    });

    if (dateFrom) {
        dateFrom.addEventListener('change', linkLimits);
    }
    if (dateTo) {
        dateTo.addEventListener('change', linkLimits);
    }

    linkLimits();
    markActiveChip();
})();
