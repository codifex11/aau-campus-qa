/** "Other" is always offered, last. The server creates the tag the first time it is used. */
export function withOther<T extends { tag_id: number; tag_name: string }>(list: T[]) {
  const other = list.find((t) => t.tag_name === "Other") ?? { tag_id: -1, tag_name: "Other" };
  return [...list.filter((t) => t.tag_name !== "Other"), other as T];
}
