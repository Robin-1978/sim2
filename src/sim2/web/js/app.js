import { $, OPERATOR_KEY, SKIP_EVENTS, SOUND_KEY, bundleText, icon, nearbyParticipants, parseBundle, personName, state, storageGet, toast, viewEffects } from "./core.js";
import { openActionDialog, openPursuitPicker, placeActionFeedback, renderActions, renderMobileActionBar, renderResultBeat, renderTask, renderTaskHint, renderVenture, renderVentureMode } from "./render_actions.js";
import { maybeCelebrateEvents, shareChapter } from "./celebration.js";
import { openCreatePanel, renderEntry, renderEntryInstances, renderWorldTemplates } from "./render_entry.js";
import { renderFirstShopSale, renderNeighborhood } from "./render_neighborhood.js";
import { renderCrisisStrip, renderScene, renderWorksite } from "./render_scene.js";
import { closeCharacter, closePlayerSheet, openPlayerSheet, renderFeed, renderMap, renderMiniMap, renderNpcIntentions, renderPeople, renderRouteProgress, renderTalkTargets, showMapDialog, switchTab, updateCharacterSheet } from "./render_panels.js";
import { renderLocalNews } from "./place_news.js";
import { closeEnding, dismissRecap, renderEnding, renderFacilities, renderGoals, renderOnboarding, renderRecap, renderReturnVisit, renderWorldProperties } from "./render_world.js";
import { openStory, renderStories } from "./render_stories.js";
import { activateInstance, advanceTask, beginAction, closeEditor, closeSettings, createWorldInstance, loadDialogue, loadEntryContext, loadFeed, loadInstances, loadRuntime, loadTrades, loadView, openAdmin, openEditor, openMap, openSettings, openWorldHub, providerPreferenceKey, refreshAll, renderRuntimeStatus, restorePlayer, returnToGame, runtimeCommand, selectedProvider, sendDialogue, sendTrade, showEntry, showGameScreen, startStream, submitEntry, unlockOperator, unlockOperatorFromEntry, waitFor, waitOneMinute } from "./actions.js";
import { unlockFromOwnerLink } from "./api.js";
import { applyPlayerPalette } from "./art.js";
import { armSoundOnGesture, renderSoundButton, toggleSound } from "./audio.js";
import { renderCharacter, renderClock } from "./render_character.js";
import { closeLedger, openLedger, renderLedger } from "./render_ledger.js";
import { renderHoldings } from "./render_holdings.js";
import { renderEncounters } from "./render_encounters.js";


export function renderViewChanges(previous = null) {
    const view = state.view;
    if (!view) return;
    const differences = new Map();
    const changed = (...fields) => !previous || fields.some(field => {
      if (!differences.has(field)) {
        differences.set(field, view[field] !== previous[field]
          && JSON.stringify(view[field]) !== JSON.stringify(previous[field]));
      }
      return differences.get(field);
    });
    const screen = $("game").dataset.screen;
    if (changed("ui")) applyPlayerPalette(view.ui?.palette);
    if (changed("map")) state.map = view.map;
    if (changed("world_time")) renderClock();
    if (changed("player", "inventory", "needs", "capabilities", "item_labels", "ui", "active_task", "location", "world_id", "world_properties")) {
      renderCharacter();
    }
    if (changed("ui", "world_properties", "holding_reports", "city_watch", "actions", "unavailable_actions",
                "inventory", "active_task", "street_scene", "action_guide")) {
      renderVenture();
      if (!previous || screen === "holdings" || changed("ui")) renderHoldings();
    }
    if (changed("holding_reports", "world_properties", "return_visits", "ui")) renderFirstShopSale(view);
    if (changed("location", "world_time", "world_properties", "nearby_entities", "nearby_participants", "street_scene", "city_watch",
                "ui", "actions", "unavailable_actions", "holding_reports", "active_task", "player", "inventory",
                "item_labels", "map", "alert_thresholds", "recent_outcomes", "scene_opportunities")) {
      renderScene();
      renderNpcIntentions();
      renderCrisisStrip();
    }
    if (changed("map", "location", "ui", "city_watch", "encounters", "actions", "active_task", "scene_opportunities")) renderMiniMap();
    if (changed("map", "location", "actions", "active_task")) renderRouteProgress();
    if (changed("active_task", "actions")) renderTask();
    if (changed("scene_opportunities", "pursuits", "return_visits", "actions", "unavailable_actions", "action_guide", "guide_complete", "active_task",
                "ui", "world_properties", "player", "nearby_participants", "map", "inventory", "world_time", "goals", "holding_reports")) {
      renderActions();
      renderMobileActionBar();
      renderOnboarding();
    } else if (changed("onboarding", "onboarding_progress", "onboarding_checklist")) {
      renderOnboarding();
    }
    if (changed("last_action_outcome", "recent_outcomes", "active_task", "location", "ui", "actions", "unavailable_actions", "inventory")) renderResultBeat();
    // A session-local cursor must see every view, including a return to an unchanged scene.
    renderRecap();
    if (changed("goals", "chapter", "ui")) renderGoals();
    if (changed("world_properties", "world_property_labels", "ui")) renderWorldProperties();
    if (changed("facilities")) renderFacilities();
    if (changed("city_watch", "public_projects")) renderStories();
    if (changed("encounters", "location", "nearby_participants", "active_task", "actions")
        || (view.encounters?.some(item => item.deadline != null) && changed("server_minute"))) renderEncounters();
    if (!$("ledger-drawer").classList.contains("hidden") && changed("facilities", "recipes", "goals", "ui")) renderLedger();
    if (changed("chapter", "ui")) renderEnding();
    if (changed("nearby_participants", "nearby_entities")) {
      renderTalkTargets();
      renderPeople();
    }
    if (state.selectedCharacter) {
      const resident = nearbyParticipants().find((person) => person.id === state.selectedCharacter.id);
      if (resident) updateCharacterSheet(resident);
      else closeCharacter();
    }
    renderTaskHint();
    $("last-update").textContent = `同步于 ${new Date().toLocaleTimeString("zh-CN", { hour12: false })}`;
  }


  /* ---------- Wiring ---------- */

export function wireUi() {
    $("public-accounts").addEventListener("toggle", renderWorldProperties);
    const screenIcons = {scene: "compass", holdings: "shop", handbook: "book", character: "person", journal: "pen"};
    for (const button of document.querySelectorAll(".game-nav button")) {
      button.insertAdjacentHTML("afterbegin", icon(screenIcons[button.dataset.screen]));
      button.addEventListener("click", () => showGameScreen(button.dataset.screen));
    }

    $("open-holdings").addEventListener("click", () => showGameScreen("holdings"));
    $("change-pursuit").addEventListener("click", openPursuitPicker);
    $("handbook-back").addEventListener("click", () => {
      showGameScreen("scene");
      $("handbook-nav").focus({preventScroll: true});
    });
    $("venture-world-mode").addEventListener("click", () => {
      openSettings();
      $("settings-provider").focus();
    });

    $("hud-worlds").innerHTML = icon("globe");
    $("hud-sound").innerHTML = icon("soundOff");
    $("hud-settings").innerHTML = icon("settings");
    $("settings-close").innerHTML = "";
    $("entry-worlds-refresh").innerHTML = icon("refresh");

    state.soundOn = Boolean(storageGet(SOUND_KEY, false));
    renderSoundButton();

    $("settings-refresh").addEventListener("click", () => refreshAll());
    $("hud-worlds").addEventListener("click", () => openWorldHub());
    $("hud-sound").addEventListener("click", toggleSound);
    $("hud-settings").addEventListener("click", openSettings);
    $("recap-dismiss").addEventListener("click", dismissRecap);
    $("open-ledger").addEventListener("click", openLedger);
    $("ledger-close").addEventListener("click", closeLedger);
    for (const scrim of document.querySelectorAll("[data-close-ledger]")) scrim.addEventListener("click", closeLedger);
    $("ending-continue").addEventListener("click", () => closeEnding(true));
    $("ending-share").addEventListener("click", () => shareChapter().catch(() => {}));
    $("ending-ledger").addEventListener("click", () => {
      closeEnding(true);
      openLedger();
    });
    $("ending-overlay").addEventListener("click", (event) => {
      if (event.target === $("ending-overlay")) closeEnding(true);
    });
    $("settings-close").addEventListener("click", closeSettings);
    for (const scrim of document.querySelectorAll("[data-close-drawer]")) scrim.addEventListener("click", closeSettings);
    $("settings-provider").addEventListener("change", () => {
      const value = String($("settings-provider").value || "");
      try { localStorage.setItem(providerPreferenceKey(), value || "default"); } catch (error) { /* ignore */ }
      if (state.playerId) toast(value === "offline" ? "已切换到仅规则推进" : `同步推进将使用模型：${value || "默认"}`, "ok");
      renderRuntimeStatus();
    });

    $("entry-submit").addEventListener("click", (event) => submitEntry(event.currentTarget));
    $("entry-name").addEventListener("keydown", (event) => {
      if (event.key === "Enter") submitEntry($("entry-submit"));
    });
    $("entry-create-toggle").addEventListener("click", openCreatePanel);
    $("entry-browse-worlds").addEventListener("click", openCreatePanel);
    $("entry-open-editor").addEventListener("click", openEditor);
    $("new-instance-submit").addEventListener("click", (event) => createWorldInstance(event.currentTarget));
    $("entry-worlds-refresh").addEventListener("click", () => loadEntryContext());
    $("entry-operator-unlock").addEventListener("click", unlockOperatorFromEntry);
    $("entry-return").addEventListener("click", returnToGame);
    $("settings-open-worlds").addEventListener("click", () => {
      closeSettings();
      openWorldHub();
    });
    $("settings-open-editor").addEventListener("click", () => {
      closeSettings();
      openEditor();
    });
    $("settings-open-admin").addEventListener("click", () => openAdmin(""));
    $("editor-close").addEventListener("click", () => closeEditor());
    $("editor-external").addEventListener("click", () => openAdmin("authoring-view"));

    $("task-advance").addEventListener("click", (event) => {
      event.currentTarget.disabled = true;
      advanceTask("继续：").finally(() => renderTask());
    });
    $("task-wait").addEventListener("click", (event) => waitOneMinute(event.currentTarget));
    for (const button of document.querySelectorAll("[data-wait-minutes]")) {
      button.addEventListener("click", (event) => waitFor(Number(event.currentTarget.dataset.waitMinutes), event.currentTarget));
    }
    $("player-details").addEventListener("click", openPlayerSheet);
    $("scene-player-bag").addEventListener("click", openPlayerSheet);
    $("player-sheet-close").addEventListener("click", closePlayerSheet);
    for (const scrim of document.querySelectorAll("[data-close-player]")) scrim.addEventListener("click", closePlayerSheet);
    $("action-more").addEventListener("click", () => {
      state.actionExpanded = !state.actionExpanded;
      renderActions();
      renderMobileActionBar();
    });
    $("mobile-primary").addEventListener("click", (event) => {
      const bar = $("mobile-action-bar");
      if (state.view?.active_task?.bt || state.view?.active_task?.action) {
        advanceTask("继续：");
      } else if (bar._portfolio) {
        $("venture-brief").scrollIntoView({ behavior: "smooth", block: "start" });
      } else if (bar._opportunity) {
        $("opportunity-panel").scrollIntoView({ behavior: "smooth", block: "start" });
      } else if (bar._action) {
        beginAction(bar._action, event.currentTarget);
      }
    });
    $("mobile-more").addEventListener("click", () => {
      document.querySelector(".actions-panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    $("player-leave").addEventListener("click", () => showEntry("已回到世界大厅。"));

    $("talk-form").addEventListener("submit", (event) => {
      event.preventDefault();
      sendDialogue();
    });
    $("talk-target").addEventListener("change", () => {
      const person = nearbyParticipants().find((item) => item.id === $("talk-target").value);
      if (!person) return;
      state.selectedCharacter = person;
      updateCharacterSheet(person);
      loadDialogue(person.id);
      $("character-offers").replaceChildren();
      loadTrades();
    });
    $("character-close").addEventListener("click", closeCharacter);
    for (const scrim of document.querySelectorAll("[data-close-character]")) scrim.addEventListener("click", closeCharacter);
    $("trade-form").addEventListener("submit", (event) => {
      event.preventDefault();
      sendTrade(event.currentTarget);
    });

    for (const button of $("right-tabs").querySelectorAll("[data-tab]")) {
      button.addEventListener("click", () => switchTab(button.dataset.tab));
    }
    $("open-map").addEventListener("click", openMap);
    $("mini-map-expand").addEventListener("click", openMap);
    $("feed-more").addEventListener("click", () => {
      state.feedLimit += 28;
      renderFeed();
    });

    $("instance-activate").addEventListener("click", activateInstance);
    $("instance-refresh").addEventListener("click", loadInstances);
    $("operator-unlock").addEventListener("click", unlockOperator);
    $("runtime-start").addEventListener("click", () => runtimeCommand("start", {
      provider: selectedProvider() || undefined,
      max_world_minutes: 1440,
      max_llm_calls: 120,
    }));
    $("runtime-pause").addEventListener("click", () => runtimeCommand("pause", { reason: "game-settings" }));
    $("runtime-stop").addEventListener("click", () => runtimeCommand("stop", { reason: "game-settings" }));
    $("runtime-step").addEventListener("click", () => runtimeCommand("step", {}));

    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (!$("ending-overlay").classList.contains("hidden")) {
        closeEnding(true);
        return;
      }
      if (!$("ledger-drawer").classList.contains("hidden")) {
        closeLedger();
        return;
      }
      if (!$("editor-overlay").classList.contains("hidden")) {
        closeEditor();
        return;
      }
      if (!$("player-drawer").classList.contains("hidden")) {
        closePlayerSheet();
        return;
      }
      if (!$("character-drawer").classList.contains("hidden")) {
        closeCharacter();
        return;
      }
      if (!$("settings-drawer").classList.contains("hidden")) closeSettings();
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && state.playerId && !$("game").classList.contains("hidden")) refreshAll();
    });
    window.addEventListener("message", (event) => {
      if (event.origin !== location.origin) return;
      if (event.data?.type === "sim2:close-editor") closeEditor();
    });
  }


export async function boot() {
    if (state.booted) return;
    state.booted = true;
    try {
      state.operatorToken = sessionStorage.getItem(OPERATOR_KEY) || sessionStorage.getItem("sim2_operator_token") || null;
    } catch (error) {
      state.operatorToken = null;
    }
    wireUi();
    armSoundOnGesture();
    await unlockFromOwnerLink();
    await loadEntryContext();
    const restored = await restorePlayer();
    if (!restored) {
      $("entry-screen").classList.remove("hidden");
      $("game").classList.add("hidden");
    }
    if (restored) startStream();
    state.pollTimer = window.setInterval(() => {
      if (!state.playerId || document.hidden || state.advancing) return;
      if (state.streamConnected) {
        if (Array.isArray(state.view?.ui?.chronicle_events) && Number(state.runtime?.world_minute) > Number(state.view?.server_minute)) {
          loadView().catch(() => {});
        }
        return;
      }
      loadView().catch(() => {});
      loadRuntime();
      loadFeed();
    }, 15000);
    window.setInterval(() => {
      if (!state.playerId || document.hidden || state.advancing) return;
      loadTrades();
      if (!$("character-drawer").classList.contains("hidden")) loadDialogue();
    }, 30000);
  }


Object.assign(viewEffects, {
  closeCharacter,
  closePlayerSheet,
  maybeCelebrateEvents,
  openActionDialog,
  openCreatePanel,
  openStory,
  placeActionFeedback,
  renderActions,
  renderEntry,
  renderEntryInstances,
  renderFeed,
  renderGoals,
  renderHoldings,
  renderLocalNews,
  renderMap,
  renderMiniMap,
  renderMobileActionBar,
  renderNeighborhood,
  renderResultBeat,
  renderReturnVisit,
  renderRouteProgress,
  renderStories,
  renderTask,
  renderVentureMode,
  renderViewChanges,
  renderWorksite,
  renderWorldTemplates,
  showMapDialog,
  updateCharacterSheet,
});

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
