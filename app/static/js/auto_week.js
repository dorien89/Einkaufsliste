// ── Woche füllen: Vorgaben → Vorschau → Übernehmen ────
// Nutzt weekStartStr, weekStart, DAYS, escHtml, showToast usw. aus wochenplan.js

let awOptions = null;   // Antwort von GET /api/auto-week/<Woche>
let awDays    = {};     // Tag → 'cook' | 'free' | Rezept-ID
let awItems   = [];     // aktuelle Vorschau
let awWeek    = null;
let awBusy    = false;

async function awFetch(path, body) {
    const res = await fetch(`/api/auto-week/${awWeek}${path}`, body && {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Fehler');
    return data;
}

// Verhindert Doppeltipps, solange eine Anfrage läuft
async function awRun(action) {
    if (awBusy) return;
    awBusy = true;
    try { await action(); }
    catch (e) { showToast(e.message || 'Fehler'); }
    finally { awBusy = false; }
}

function openAutoWeek() {
    awRun(async () => {
        awWeek = weekStartStr();
        awOptions = await awFetch('');
        awDays = {};
        document.getElementById('aw-backdrop').style.display = 'block';
        document.getElementById('aw-sheet').style.display = 'flex';
        renderAwOptions();
    });
}

function closeAutoWeek() {
    document.getElementById('aw-backdrop').style.display = 'none';
    document.getElementById('aw-sheet').style.display = 'none';
}

function awDayLabel(day) {
    const d = new Date(weekStart);
    d.setDate(d.getDate() + day);
    return `${DAYS[day]} ${formatDate(d)}`;
}

function awStepper(label, key, value) {
    return `<div class="aw-row">
        <span class="aw-row-label">${escHtml(label)}</span>
        <button class="wp-srv-btn" data-step="${escHtml(key)}" data-delta="-1" aria-label="${escHtml(label)} weniger">−</button>
        <span class="aw-count">${value}</span>
        <button class="wp-srv-btn" data-step="${escHtml(key)}" data-delta="1" aria-label="${escHtml(label)} mehr">+</button>
    </div>`;
}

function awChips(key) {
    return awOptions.categories.map(c => {
        const on = awOptions.prefs[key].includes(c);
        return `<button class="tag-chip${on ? ' active' : ''}" aria-pressed="${on}" data-cat-key="${key}" data-cat="${escHtml(c)}">${escHtml(c || 'Ohne Kategorie')}</button>`;
    }).join('');
}

function renderAwOptions() {
    const { prefs, days, ready_meals, focus_tags } = awOptions;
    const open = days.filter(d => !d.past);
    const body = document.getElementById('aw-body');
    const foot = document.getElementById('aw-foot');

    if (!open.length) {
        body.innerHTML = '<p class="aw-hint">Diese Woche ist schon vorbei.</p>';
        foot.innerHTML = '';
        return;
    }

    const dayRows = open.map(d => {
        const label = `<span class="aw-row-label">${awDayLabel(d.day)}</span>`;
        if (d.lunch.length) {
            return `<div class="aw-row">${label}<span class="aw-planned">Geplant: ${escHtml(d.lunch.join(', '))}</span></div>`;
        }
        const choice = awDays[d.day] ?? 'cook';
        const option = (value, text) =>
            `<option value="${value}"${String(choice) === String(value) ? ' selected' : ''}>${escHtml(text)}</option>`;
        return `<div class="aw-row">${label}
            <select class="aw-select" data-day="${d.day}" aria-label="Vorgabe für ${awDayLabel(d.day)}">
                ${option('cook', 'Kochen')}
                ${option('free', 'Nichts planen')}
                ${ready_meals.map(r => option(r.id, r.name)).join('')}
            </select></div>`;
    }).join('');

    const detailsOpen = document.getElementById('aw-details')?.open;
    body.innerHTML = `
        <h3>Mittagessen</h3>
        ${dayRows}
        <h3>Fokus diese Woche</h3>
        <p class="aw-hint">So oft soll es vorkommen. 0 = egal.</p>
        ${focus_tags.map(t => awStepper(t, 'focus:' + t, prefs.focus[t] || 0)).join('')}
        <h3>Abends Brotzeit</h3>
        ${awStepper('Dazu ein Snack an … Abenden', 'snacks', prefs.snacks)}
        <details id="aw-details"${detailsOpen ? ' open' : ''}>
            <summary>Aus welchen Kategorien?</summary>
            <p class="aw-hint">Mittagessen (Suppen sind immer dabei)</p>
            <div class="tag-chips">${awChips('lunch_categories')}</div>
            <p class="aw-hint">Snacks</p>
            <div class="tag-chips">${awChips('snack_categories')}</div>
        </details>`;
    foot.innerHTML = '<button class="wp-to-list-btn" data-aw="suggest">Vorschlag machen</button>';
}

function renderAwPreview(notes) {
    const rows = awItems.map((it, i) => `<div class="aw-row">
        <span class="aw-day">${awDayLabel(it.day)}<small>${SLOTS[it.slot]}</small></span>
        <span class="aw-row-label">${escHtml(it.recipe.name)}
            <small>${escHtml(it.kind === 'ready' ? 'Vorgabe' : it.kind === 'snack' ? 'Snack' : it.recipe.tags.join(' · '))}</small></span>
        ${it.kind === 'ready' ? '' : `<button class="aw-icon" data-swap="${i}" aria-label="${escHtml(it.recipe.name)} tauschen">🔄</button>`}
        <button class="aw-icon" data-remove="${i}" aria-label="${escHtml(it.recipe.name)} entfernen">✕</button>
    </div>`).join('');
    const noteHtml = (notes || []).map(n => `<p class="aw-note">${escHtml(n)}</p>`).join('');
    document.getElementById('aw-body').innerHTML =
        noteHtml + (rows || '<p class="aw-hint">Keine Vorschläge – alles ist schon geplant oder freigehalten.</p>');
    document.getElementById('aw-foot').innerHTML = `
        ${awItems.length ? '<button class="wp-to-list-btn" data-aw="apply">Übernehmen</button>' : ''}
        <div class="aw-foot-row">
            <button class="aw-secondary" data-aw="back">← Vorgaben</button>
            <button class="aw-secondary" data-aw="suggest">Neu würfeln</button>
        </div>`;
}

function awSuggest() {
    return awRun(async () => {
        const data = await awFetch('/suggest', { ...awOptions.prefs, days: awDays });
        awItems = data.items.map(it => ({ ...it, seen: [] }));
        const notes = data.unmet.map(u => `${u.tag}: ${u.missing}× nicht möglich – zu wenig passende Rezepte oder freie Tage.`);
        if (data.empty_days) {
            notes.push(`${data.empty_days} ${data.empty_days === 1 ? 'Tag bleibt' : 'Tage bleiben'} frei – zu wenig passende Rezepte.`);
        }
        renderAwPreview(notes);
        document.getElementById('aw-body').scrollTop = 0;
    });
}

function awSwap(index) {
    return awRun(async () => {
        const item = awItems[index];
        const others = awItems.filter(it => it !== item).map(it => it.recipe.id);
        const ask = () => awFetch('/swap', {
            ...awOptions.prefs, kind: item.kind, recipe_id: item.recipe.id, exclude: [...others, ...item.seen]
        });
        let { recipe, lost } = await ask();
        if (!recipe && item.seen.length) {  // alle durch: wieder von vorn
            item.seen = [];
            ({ recipe, lost } = await ask());
        }
        if (!recipe) { showToast('Kein anderes passendes Rezept'); return; }
        item.seen.push(item.recipe.id);
        item.recipe = recipe;
        if (lost.length) showToast(`${lost.join(', ')} kommt damit einmal weniger vor`);
        const scroll = document.getElementById('aw-body').scrollTop;
        renderAwPreview();
        document.getElementById('aw-body').scrollTop = scroll;
    });
}

function awApply() {
    return awRun(async () => {
        const data = await awFetch('/apply', {
            items: awItems.map(it => ({ day: it.day, slot: it.slot, recipe_id: it.recipe.id }))
        });
        closeAutoWeek();
        await loadWeek();
        render();
        if (!overviewMode) toggleOverview(); else renderOverview();
        showToast(`${data.added} Mahlzeiten geplant` + (data.skipped ? `, ${data.skipped} waren schon belegt` : ''));
    });
}

document.getElementById('wp-auto-btn').addEventListener('click', openAutoWeek);

document.getElementById('aw-sheet').addEventListener('change', e => {
    if (!e.target.matches('.aw-select')) return;
    const v = e.target.value;
    awDays[e.target.dataset.day] = /^\d+$/.test(v) ? parseInt(v) : v;
});

document.getElementById('aw-sheet').addEventListener('click', e => {
    const btn = e.target.closest('button');
    if (!btn) return;
    const { step, delta, cat, catKey, swap, remove, aw } = btn.dataset;
    const prefs = awOptions && awOptions.prefs;
    if (step) {
        const clamp = n => Math.max(0, Math.min(7, n + parseInt(delta)));
        if (step === 'snacks') prefs.snacks = clamp(prefs.snacks);
        else { const t = step.slice(6); prefs.focus[t] = clamp(prefs.focus[t] || 0); }
        renderAwOptions();
    } else if (catKey) {
        prefs[catKey] = prefs[catKey].includes(cat) ? prefs[catKey].filter(c => c !== cat) : [...prefs[catKey], cat];
        renderAwOptions();
    } else if (swap !== undefined) awSwap(parseInt(swap));
    else if (remove !== undefined) { if (!awBusy) { awItems.splice(parseInt(remove), 1); renderAwPreview(); } }
    else if (aw === 'suggest') awSuggest();
    else if (aw === 'back') renderAwOptions();
    else if (aw === 'apply') awApply();
});
