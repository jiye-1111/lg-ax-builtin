// Ownership belongs to a specific placed unit. Another unit with the same SKU may be a new purchase.
export const isOwnedPlacement = (p) => p.purchase_source === "owned";
export const purchasePlacements = (placements) => placements.filter((p) => !p.sku.startsWith("decor:") && !isOwnedPlacement(p));
