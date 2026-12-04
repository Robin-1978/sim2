export type Json = null | boolean | number | string | Json[] | {[key: string]: Json | undefined};
export type ObjectData = {[key: string]: Json | undefined};

export interface Place {
  id: string;
  name: string;
  description?: string;
  artwork?: string;
}
export interface Person extends Place {
  portrait?: string;
  role?: string;
  profile?: string;
  origin_name?: string;
  active_behavior_label?: string;
  can_talk?: boolean;
  topics?: {id: string; question: string}[];
  attributes?: {id: string; label: string; value: Json; unit?: string; cost_mode?: string; kind?: string}[];
  summary?: string;
  personal_request?: {summary?: string; choices?: {behavior: string; label?: string}[]};
}
export interface Action {
  ref: string;
  name?: string;
  choice?: string;
  summary?: string;
  purpose?: string;
  time?: string;
  cost?: Json[];
  impact?: Json[];
  label?: string;
  kind?: string;
  destination_id?: string;
  effect?: string;
  goal_tags?: string[];
  reasons?: string[];
  target_required?: boolean;
  target?: string | Record<string, Json>;
  target_options?: {id: string; name?: string}[];
  parameters?: string[] | Record<string, Json>;
  parameter_options?: Record<string, {name?: string; value: string}[]>;
  numeric_parameters?: Record<string, {minimum?: number; maximum?: number; default?: number}>;
}
export interface Activity {
  bt?: string;
  action?: string;
  name?: string;
  remaining_minutes?: number;
}
export interface Task {
  task_id: string;
  state: "queued" | "running" | "completed" | "failed" | "cancelled";
  requested_minutes: number;
  completed_minutes: number;
  start_minute: number;
  world_minute: number;
  message?: string;
  error?: string;
}
export interface MapPlace extends Place {
  position?: {x: number; y: number} | null;
  open?: boolean;
  closed_reason?: string;
  routes?: string[];
}
export interface PlayerView {
  status: "ok";
  revision: number;
  server_minute: number;
  world_id: string;
  world_time?: {minute: number; day?: number; time_of_day?: string; minute_of_day?: number; label?: string};
  player: Person;
  location: Place;
  nearby_participants?: Person[];
  inventory: Record<string, number>;
  needs: Record<string, Json>;
  capabilities?: {id: string; label: string; value: number}[];
  item_labels?: Record<string, string>;
  actions: Action[];
  unavailable_actions?: Action[];
  active_task?: Activity | null;
  last_action_outcome?: {status: string; message: string} | null;
  scene_opportunities?: {main?: Opportunity; opening?: {ref: string}[]};
  map?: {
    nodes?: MapPlace[];
    edges?: {from: string; to: string; minutes: number}[];
  };
  ui?: ObjectData;
  ui_key?: string;
  routes?: ObjectData[];
  holding_reports?: Record<string, ObjectData>;
  city_watch?: Json;
  street_scene?: Json;
  goals?: ObjectData[];
  pursuits?: ObjectData[];
  return_visits?: ObjectData[];
  relationships?: ObjectData[];
  world_properties?: Record<string, Json>;
  world_property_labels?: Record<string, ObjectData>;
  action_guide?: {entries?: ObjectData[]};
  onboarding?: ObjectData;
  chapter?: ObjectData | null;
  recap?: ObjectData;
  facilities?: ObjectData[];
  recipes?: ObjectData[];
}
export interface Opportunity {
  ref?: string;
  title?: string;
  label?: string;
  summary?: string;
  refs?: string[];
  goal?: {label?: string; summary?: string};
}
export interface World extends Place {
  world_id?: string;
  title?: string;
  cover_art?: string;
  premise?: string;
}
export interface Instance {
  id: string;
  instance_id?: string;
  world_id?: string;
  active?: boolean;
  db_path?: string;
  world_minute?: number;
}
export interface Entry {
  status: string;
  instance_id?: string;
  session_generation?: string | number;
  players?: Person[];
  origins?: (Place & {summary?: string})[];
  can_create_player?: boolean;
}
export interface Runtime {
  state?: string;
  running?: boolean;
  world_minute?: number;
  provider?: string;
  available_providers?: (string | {id: string; label?: string})[];
  llm_configured?: boolean;
  manual_model_opt_in?: boolean;
  llm_calls?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  stop_reason?: string;
  last_error?: string;
  history?: ObjectData[];
}
export interface Context {
  entry: Entry;
  world: World;
  worlds: World[];
  instances: Instance[];
}
export interface EventRecord {
  event_id: number;
  event_type: string;
  world_minute?: number;
  summary?: string;
  narrative?: string;
  actor?: string;
  public?: ObjectData;
}
