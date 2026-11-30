/**
 * Up to two initials for an avatar, taken from the first and last words of
 * a display name ("Dr. Asha Rao" → "AR"). Honorifics are skipped so doctors
 * are not all rendered as "D". Returns "?" when nothing usable remains, so
 * an avatar never renders empty.
 */
const HONORIFICS = new Set(["dr", "dr.", "mr", "mr.", "mrs", "mrs.", "ms", "ms.", "prof", "prof."]);

export function initialsOf(name: string): string {
  const words = name
    .trim()
    .split(/\s+/)
    .filter((word) => word && !HONORIFICS.has(word.toLowerCase()));
  if (words.length === 0) return "?";
  const first = words[0].charAt(0);
  const last = words.length > 1 ? words[words.length - 1].charAt(0) : "";
  return `${first}${last}`.toUpperCase();
}
