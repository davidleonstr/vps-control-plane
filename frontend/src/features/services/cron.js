const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const WEEKDAYS = DAYS.slice(0, 7);
const pad = (n) => String(n).padStart(2, "0");
const isNumber = (v) => /^\d+$/.test(v);

/** Turn a schedule into the builder's fields, or "custom" when it has no simple form. */
export function parseSchedule(schedule) {
  const [minute, hour, day, month, weekday] = schedule.split(" ");
  const base = { mode: "custom", every: 5, minute: 0, time: "03:00", weekday: 1, day: 1, custom: schedule };
  if (month !== "*") return base;
  const rest = day === "*" && weekday === "*";
  if (rest && hour === "*" && /^\*\/\d+$/.test(minute)) return { ...base, mode: "minutes", every: Number(minute.slice(2)) };
  if (rest && hour === "*" && isNumber(minute)) return { ...base, mode: "hourly", minute: Number(minute) };
  if (!isNumber(minute) || !isNumber(hour)) return base;
  const time = `${pad(hour)}:${pad(minute)}`;
  if (rest) return { ...base, mode: "daily", time };
  if (day === "*" && isNumber(weekday)) return { ...base, mode: "weekly", time, weekday: Number(weekday) % 7 };
  if (weekday === "*" && isNumber(day)) return { ...base, mode: "monthly", time, day: Number(day) };
  return base;
}

export function buildSchedule(f) {
  const [hour, minute] = f.time.split(":").map(Number);
  return {
    minutes: `*/${f.every} * * * *`,
    hourly: `${f.minute} * * * *`,
    daily: `${minute} ${hour} * * *`,
    weekly: `${minute} ${hour} * * ${f.weekday}`,
    monthly: `${minute} ${hour} ${f.day} * *`,
    custom: f.custom.trim().replace(/\s+/g, " "),
  }[f.mode];
}

export function describe(schedule) {
  const f = parseSchedule(schedule);
  return {
    minutes: `Every ${f.every} minutes`,
    hourly: `Every hour at minute ${f.minute}`,
    daily: `Every day at ${f.time}`,
    weekly: `Every ${DAYS[f.weekday]} at ${f.time}`,
    monthly: `Day ${f.day} of every month at ${f.time}`,
    custom: `Custom schedule: ${schedule}`,
  }[f.mode];
}
