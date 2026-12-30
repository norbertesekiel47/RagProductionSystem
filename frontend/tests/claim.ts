/** Matches a whole sentence of an answer. Its last word is an element of its own, so the plain text search misses it. */
export const claim = (words: RegExp) => (_: string, element: Element | null) =>
  element !== null &&
  element.classList.contains("claim") &&
  words.test(element.textContent ?? "");
