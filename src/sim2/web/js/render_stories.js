import { showGameScreen } from "./actions.js";
import { $, el, formatMinute, state } from "./core.js";
import { switchTab } from "./render_panels.js";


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
    for (const [id, {issue, chapters}] of threads) {
        const title = issue?.objective || chapters[0]?.question || chapters[0]?.title;
        if (!title) continue;
        const details = el("details", "story-thread");
        details.open = id === focus || expanded.has(id);
        details.dataset.agenda = id;
        const summary = el("summary", "", title);
        if (issue?.stage) summary.append(el("small", "hint", issue.stage));
        details.append(summary);
        if (issue?.origin) details.append(el("p", "", issue.origin));
        const assessment = godAssessment(issue);
        if (assessment) details.append(el("p", "hint", `God · ${assessment}`));
        if (issue?.pending?.length) details.append(el("p", "hint", `待观察 · ${issue.pending.join("、")}`));
        if (!chapters.length) details.append(el("p", "hint", "正在观察，尚无已发布章节。"));
        for (const chapter of [...chapters].sort((a, b) => a.event_id - b.event_id)) {
            const director = chapter.event_type?.startsWith("director.");
            const article = el("article", "story-chapter");
            article.append(
                el("small", "hint", `${director ? "Director" : "Story"} · ${formatMinute(chapter.world_minute)}`),
                el("h3", "", director ? (chapter.event_type === "director.issue.resolved" ? "结果已核实" : "观察有新进展") : chapter.title),
                el("p", "", chapter.summary),
            );
            if (chapter.evidence?.length) {
                const evidence = el("ul", "story-evidence");
                evidence.setAttribute("aria-label", "事件依据");
                for (const event of chapter.evidence) {
                    evidence.append(el("li", "", [`#${event.id}`, event.place, event.summary].filter(Boolean).join(" · ")));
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
