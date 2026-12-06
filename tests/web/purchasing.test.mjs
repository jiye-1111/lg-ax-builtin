import test from 'node:test';
import assert from 'node:assert/strict';
import {purchasePlacements, isOwnedPlacement} from '../../apps/web/js/purchasing.js';

test('same SKU: only the explicitly reused unit is excluded from purchasing', () => {
  const reused = {sku: 'A', purchase_source: 'owned', source_owned_id: 'own1'};
  const added = {sku: 'A', purchase_source: 'new'};
  const legacy = {sku: 'A'};
  const cabinet = {sku: 'decor:cab_base'};
  assert.deepEqual(purchasePlacements([reused, added, legacy, cabinet]), [added, legacy]);
  assert.equal(isOwnedPlacement(reused), true);
  assert.equal(isOwnedPlacement(legacy), false);
});
