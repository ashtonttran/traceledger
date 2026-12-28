import assert from 'node:assert/strict';
import test from 'node:test';
import { money } from './format.ts';

test('money formatting preserves exact pence beyond the safe integer range', () => {
  assert.equal(money('9007199254740993.19'), '£9,007,199,254,740,993.19');
  assert.equal(money('10004.78'), '£10,004.78');
  assert.equal(money('0'), '£0.00');
});
test('missing amounts stay missing, rather than becoming zero', () => {
  assert.equal(money(null), '—');
  assert.equal(money(undefined), '—');
  assert.equal(money('not a number'), '—');
  assert.equal(money('1.005'), '—'); // Only canonical penny amounts belong in this formatter.
});
test('negative and small amounts keep their sign and pennies', () => {
  assert.equal(money('-0.01'), '−£0.01');
  assert.equal(money('1.5'), '£1.50');
});
