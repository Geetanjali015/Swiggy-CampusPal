/** CamPal's curated avatars (static SVGs in /public/avatars). The chosen one is
 * saved as the profile's avatar URL, so it shows everywhere a user appears. */
export const AVATARS = [
  { key: "pizza", label: "Pizza slice" },
  { key: "burger", label: "Burger" },
  { key: "donut", label: "Donut" },
  { key: "icecream", label: "Ice cream" },
  { key: "momo", label: "Momo" },
  { key: "coffee", label: "Coffee cup" },
  { key: "avocado", label: "Avocado" },
  { key: "cupcake", label: "Cupcake" },
  { key: "watermelon", label: "Watermelon" },
  { key: "taco", label: "Taco" },
  { key: "egg", label: "Fried egg" },
  { key: "cookie", label: "Cookie" },
].map((a) => ({ ...a, url: `/avatars/${a.key}.svg` }));
