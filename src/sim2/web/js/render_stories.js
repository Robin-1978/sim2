import { showGameScreen } from "./actions.js";
import { $, el, formatMinute, state } from "./core.js";
import { switchTab } from "./render_panels.js";
import { placeButton, toggleStoryTracking, tracksStory } from "./place_news.js";


const godAssessments = {
    existing_path: "找到已有做法",
    blocked: "等待条件满足",
    already_done: "已找到结果回执",
    unclassified: "核查仍待确认",
    intervened: "已补充世界内容",
};


function godAssessment(issue) {
    return godAssessments[issue?.god_assessment] || (issue?.god_status === "wait" ? "等待后续证据" : "");
}


export function openStory(id) {
    showGameScreen("journal");
    switchTab("feed");
    renderStories(id);
    const story = [...$("journal-story-list").children].find(node => node.dataset.agenda === id);
    const destination = story?.querySelector("summary") || $("journal-stories-title");
    destination.scrollIntoView({block: "nearest"});
    destination.focus({preventScroll: true});
}


export function renderCityDirections(watch) {
    const panel = $("city-direction");
    const directions = watch.directions?.length ? watch.directions : [watch.direction].filter(Boolean);
    panel.classList.toggle("hidden", !directions.length);
    panel.replaceChildren();
    for (const issue of directions.slice(0, 3)) {
        const article = el("article", "city-agenda");
        article.append(
            el("small", "hint", ["Director", issue.stage].filter(Boolean).join(" · ")),
            el("h3", "", issue.objective),
        );
        if (issue.choice || issue.evidence || issue.origin) {
            article.append(el("p", "", issue.evidence || issue.choice || issue.origin));
        }
        const assessment = godAssessment(issue);
        if (assessment) article.append(el("p", "hint", `God · ${assessment}`));
        if (issue.place_id) article.append(placeButton(issue.place_id, `在地图上找${issue.place}`));
        if (issue.id) {
            const published = watch.agenda_chapters?.some(chapter => chapter.agenda_id === issue.id
                && !chapter.event_type?.startsWith("director."));
            const story = el("button", "text-button", published ? "去纪事看这条故事" : "查看议题进展");
            story.type = "button";
            story.onclick = () => openStory(issue.id);
            article.append(story);
        }
        panel.append(article);
    }
    if (directions.length > 3) {
        const more = el("button", "text-button", `查看全部 ${directions.length} 条议题`);
        more.type = "button";
        more.onclick = () => openStory();
        panel.append(more);
    }
}


export function renderStories(focus) {
    const watch = state.view?.city_watch || {};
    const list = $("journal-story-list");
    const expanded = new Set([...list.children].filter(node => node.open).map(node => node.dataset.agenda));
    const threads = new Map((watch.directions || []).map(issue => [issue.id, {issue, chapters: []}]));
    for (const chapter of watch.agenda_chapters || []) {
        if (!chapter.agenda_id) continue;
        if (!threads.has(chapter.agenda_id)) threads.set(chapter.agenda_id, {chapters: []});
        threads.get(chapter.agenda_id).chapters.push(chapter);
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
    for (const [id, {issue, chapters}] of threads) {
        const title = issue?.objective || chapters[0]?.question || chapters[0]?.title;
        if (!title) continue;
        const details = el("details", "story-thread");
        details.open = id === focus || expanded.has(id);
        details.dataset.agenda = id;
        const summary = el("summary", "", title);
        if (issue?.stage) summary.append(el("small", "hint", issue.stage));
        details.append(summary);
        if (issue?.place_id) {
            const controls = el("div", "story-controls");
            const tracked = tracksStory(id);
            const track = el("button", "text-button", tracked ? "取消追踪" : "追踪这条线索");
            track.type = "button";
            track.dataset.trackStory = id;
            track.setAttribute("aria-pressed", String(tracked));
            track.onclick = () => toggleStoryTracking(id);
            controls.append(placeButton(issue.place_id, `在地图上找${issue.place}`), track);
            details.append(controls);
        }
        if (issue?.origin) details.append(el("p", "", issue.origin));
        const assessment = godAssessment(issue);
        if (assessment) details.append(el("p", "hint", `God · ${assessment}`));
        if (issue?.pending?.length) details.append(el("p", "hint", `待观察 · ${issue.pending.join("、")}`));
        if (!chapters.length) details.append(el("p", "hint", "正在观察，尚无已发布章节。"));
        const godReceipts = (watch.role_receipts || []).filter(row => row.role === "god"
            && (row.agenda_id === id || row.id === issue?.god_event_id))
            .map(row => ({...row, event_id: row.id, world_minute: row.minute}));
        for (const chapter of [...chapters, ...godReceipts].sort((a, b) => a.event_id - b.event_id)) {
            const director = chapter.event_type?.startsWith("director.");
            const source = chapter.role === "god" ? "God" : director ? "Director" : "Story";
            const article = el("article", "story-chapter");
            article.append(
                el("small", "hint", `${source} · ${formatMinute(chapter.world_minute)}`),
                el("h3", "", director ? (chapter.event_type === "director.issue.resolved" ? "结果已核实" : "观察有新进展") : chapter.title),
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
        if (issue?.evidence) details.append(el("p", "hint", issue.evidence));
        list.append(details);
    }
    $("journal-stories").classList.toggle("hidden", !list.childElementCount);
}
