import type { CustomChatCommand } from "./api";

export function commandIntervalSeconds(command: Pick<CustomChatCommand, "timer_seconds" | "timer_minutes">): number {
  return command.timer_seconds ?? command.timer_minutes * 60;
}

export function commandCategory(command: Pick<CustomChatCommand, "timer_seconds" | "timer_minutes">): "custom" | "timers" {
  return commandIntervalSeconds(command) > 0 ? "timers" : "custom";
}

export function commandsForTab(items: CustomChatCommand[], tab: "builtins" | "custom" | "timers"): CustomChatCommand[] {
  return items.filter(item => commandCategory(item) === tab);
}
