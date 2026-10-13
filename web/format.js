export const money = (x) =>
  Number(x) === 0
    ? "Free"
    : new Intl.NumberFormat("en-AU", {
        style: "currency",
        currency: "AUD",
      }).format(x);
// Integer cents avoid float multiplication in the displayed total. Server binds Decimal.
export const total = (price, quantity) => {
  const [whole, fraction = ""] = String(price).split(".");
  const cents =
    (BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"))) * BigInt(quantity);
  return `${cents / 100n}.${String(cents % 100n).padStart(2, "0")}`;
};
export const when = (x) =>
  new Intl.DateTimeFormat("en-AU", {
    timeZone: "Australia/Sydney",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(x));
export const dayOf = (x) =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Australia/Sydney",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(x));

// Fresh publication times, computed from the latest server-adjusted clock.
export function publicationWindow(timestamp) {
  return Object.fromEntries(
    [
      ["start", 10],
      ["end", 40],
      ["safe", 60],
    ].map(([key, minutes]) => [
      key,
      new Date(timestamp + minutes * 60000).toISOString(),
    ]),
  );
}
