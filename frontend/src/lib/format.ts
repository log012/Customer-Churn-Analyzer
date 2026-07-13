/** Indian digit grouping (₹12,34,567) - last 3 digits, then groups of 2 -
 * which JavaScript's built-in `toLocaleString` doesn't produce without a
 * locale database. Ported directly from streamlit_demo/ui_common.py's
 * format_inr, same reasoning, same algorithm. */
export function formatINR(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "₹0";

  const rounded = Math.round(amount);
  const negative = rounded < 0;
  const digits = String(Math.abs(rounded));

  let grouped: string;
  if (digits.length <= 3) {
    grouped = digits;
  } else {
    const lastThree = digits.slice(-3);
    let rest = digits.slice(0, -3);
    const groups: string[] = [];
    while (rest.length > 2) {
      groups.unshift(rest.slice(-2));
      rest = rest.slice(0, -2);
    }
    if (rest) groups.unshift(rest);
    grouped = `${groups.join(",")},${lastThree}`;
  }

  return `${negative ? "-" : ""}₹${grouped}`;
}
