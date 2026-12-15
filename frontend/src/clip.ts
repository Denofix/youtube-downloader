// A blank boundary uses the beginning/end. Accept both keyboard decimal separators.
// Keep the same precision as the timestamps passed to FFmpeg.
export function seconds(text: string, fallback: number) {
  const value = text.trim().replace(",", ".");
  if (!value) return fallback;
  return /^(?:\d+(?:\.\d{0,6})?|\.\d{1,6})$/.test(value) ? Number(value) : NaN;
}

export function clipWindow(start: string, end: string, duration: number) {
  const from = seconds(start, 0);
  const to = seconds(end, duration);
  if (!(from >= 0 && from < to && to <= duration)) return null;
  return {
    seconds: Number((to - from).toFixed(6)),
    parameters: {
      ...(start.trim() && { trim_start: from }),
      ...(end.trim() && { trim_end: to }),
    },
  };
}
