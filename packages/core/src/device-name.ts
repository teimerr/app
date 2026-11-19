/**
 * A name for a browser in the account's list of signed-in devices, such as
 * "Firefox on Windows", from its user agent. Nothing more precise: the list
 * should help someone recognise a device, not fingerprint it.
 */
export function browserDeviceName(userAgent: string): string {
  const browser = firstMatch(BROWSERS, userAgent) ?? 'A browser';
  const system = firstMatch(SYSTEMS, userAgent);
  return system === undefined ? browser : `${browser} on ${system}`;
}

type Rule = readonly [RegExp, string];

// Order matters: Edge's user agent names Chrome too, and Chrome's names Safari.
const BROWSERS: readonly Rule[] = [
  [/Edg(A|iOS)?\//, 'Edge'],
  [/Firefox\/|FxiOS\//, 'Firefox'],
  [/Chrome\/|CriOS\//, 'Chrome'],
  [/Safari\//, 'Safari'],
];
const SYSTEMS: readonly Rule[] = [
  [/iPhone|iPad/, 'iOS'],
  [/Android/, 'Android'],
  [/Mac OS X|Macintosh/, 'macOS'],
  [/Windows/, 'Windows'],
  [/Linux|X11/, 'Linux'],
];

function firstMatch(rules: readonly Rule[], text: string): string | undefined {
  return rules.find(([pattern]) => pattern.test(text))?.[1];
}
