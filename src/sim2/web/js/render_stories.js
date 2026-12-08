import { showGameScreen } from "./actions.js";
import { $, el, formatMinute, state } from "./core.js";
import { switchTab } from "./render_panels.js";
import { placeButton, toggleStoryTracking, tracksStory } from "./place_news.js";


export function openStory(id) {
    showGameScreen("journal");
    switchTab("feed");
    renderStories(id);
    const story = [...$("journal-story-list").children].find(node => node.dataset.direction === id);
    const destination = story?.querySelector("summary") || $("journal-stories-title");
    destination.scrollIntoView({block: "nearest"});
    destination.focus({preventScroll: true});
}


export function renderCityDirections(watch) {
    const panel = $("city-direction");
    const directions = watch.directions?.length ? watch.directions : [watch.direction].filter(Boolean);
    panel.classList.toggle("hidden", !directions.length);
    panel.replaceChildren();
    for (const direction of directions.slice(0, 3)) {
        const article = el("article", "city-direction-card");
        article.append(
            el("small", "hint", ["Director", direction.stage].filter(Boolean).join(" · ")),
            el("h3", "", direction.objective),
        );
        if (direction.choice || direction.evidence || direction.origin) {
            article.append(el("p", "", direction.evidence || direction.choice || direction.origin));
        }
        if (direction.place_id) article.append(placeButton(direction.place_id, `在地图上找${direction.place}`));
        if (direction.id) {
            const published = watch.story_chapters?.some(chapter => chapter.direction_id === direction.id);
            const story = el("button", "text-button", published ? "去纪事看这条演化" : "查看世界演化");
            story.type = "button";
            story.onclick = () => openStory(direction.id);
            article.append(story);
        }
        panel.append(article);
    }
    if (directions.length > 3) {
        const more = el("button", "text-button", `查看全部 ${directions.length} 条世界走向`);
        more.type = "button";
        more.onclick = () => openStory();
        panel.append(more);
    }
}


export function renderStories(focus) {
    const watch = state.view?.city_watch || {};
    const list = $("journal-story-list");
    const expanded = new Set([...list.children].filter(node => node.open).map(node => node.dataset.direction));
    const threads = new Map((watch.directions || []).map(direction => [direction.id, {direction, chapters: []}]));
    for (const chapter of watch.story_chapters || []) {
        const id = chapter.direction_id || `story:${chapter.event_id}`;
        if (!threads.has(id)) threads.set(id, {direction: null, chapters: []});
        threads.get(id).chapters.push(chapter);
    }
    list.replaceChildren();
    for (const project of state.view?.public_projects || []) {
        const article = el("article", "story-chapter");
        article.append(el("h3", "", project.title), el("p", "", project.objective));
        const verified = project.completed.at(-1)?.label;
        if (verified) article.append(el("p", "hint", `已核实 · ${verified}`));
        if (project.next_step?.label) article.append(el("p", "hint", `待核实 · ${project.next_step.label}`));
        list.append(article);
    }
    for (const [id, {direction, chapters}] of threads) {
        const title = direction?.objective || chapters[0]?.title;
        if (!title) continue;
        const details = el("details", "story-thread");
        details.open = id === focus || expanded.has(id);
        details.dataset.direction = id;
        const summary = el("summary", "", title);
        if (direction?.stage) summary.append(el("small", "hint", direction.stage));
        details.append(summary);
        if (direction?.place_id) {
            const controls = el("div", "story-controls");
            const tracked = tracksStory(id);
            const track = el("button", "text-button", tracked ? "取消追踪" : "追踪这条线索");
            track.type = "button";
            track.dataset.trackStory = id;
            track.setAttribute("aria-pressed", String(tracked));
            track.onclick = () => toggleStoryTracking(id);
            controls.append(placeButton(direction.place_id, `在地图上找${direction.place}`), track);
            details.append(controls);
        }
        if (direction?.choice) details.append(el("p", "", direction.choice));
        if (direction?.origin) details.append(el("p", "", direction.origin));
        if (!chapters.length) details.append(el("p", "hint", "等待 Story 将世界回执转化为新章节。"));
        const linkedEvidence = new Set(direction?.linked_evidence_ids || []);
        const godReceipts = (watch.role_receipts || []).filter(row => row.role === "god"
            && (linkedEvidence.has(row.source_id) || row.evidence_ids?.some(receipt => linkedEvidence.has(receipt))))
            .map(row => ({...row, event_id: row.id, world_minute: row.minute}));
        for (const chapter of [...chapters, ...godReceipts].sort((a, b) => a.event_id - b.event_id)) {
            const source = chapter.role === "god" ? "God" : "Story";
            const article = el("article", "story-chapter");
            article.append(
                el("small", "hint", `${source} · ${formatMinute(chapter.world_minute)}`),
                el("h3", "", chapter.title),
                el("p", "", chapter.summary),
            );
            if (chapter.evidence?.length) {
                const evidence = el("ul", "story-evidence");
                evidence.setAttribute("aria-label", "事件依据");
                for (const event of chapter.evidence) {
                    const receipt = el("li", "", [`#${event.id}`, event.place, event.summary].filter(Boolean).join(" · "));
                    if (event.place_id) receipt.append(placeButton(event.place_id, `定位${event.place}`));
                    if (event.player_participated) receipt.append(el("small", "story-participation", "你参与了这件事"));
                    evidence.append(receipt);
                }
                article.append(evidence);
            }
            details.append(article);
        }
        if (direction?.evidence) details.append(el("p", "hint", direction.evidence));
        list.append(details);
    }
    $("journal-stories").classList.toggle("hidden", !list.childElementCount);
}
