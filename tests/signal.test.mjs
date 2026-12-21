import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import signal from '../src/signal.js';

const rules = JSON.parse(readFileSync(new URL('../src/signal-rules.json', import.meta.url), 'utf8'));

test('codes are ordered: each band adds one more 1', () => {
  const { codes } = signal.encode(rules, { self_assessment: 'a_performance', years_in_business: 'under_1' });
  assert.deepEqual(codes, { self_assessment: '1110', years_in_business: '0000' });
  const order = Object.values(rules.questions.self_assessment.codes);
  assert.deepEqual([...order].sort(), order, 'codes sort in band order');
});

test('the line sits at B performance and one year in business', () => {
  const cases = [
    ['d_performance', 'over_5', false],
    ['c_performance', 'over_5', false],
    ['b_performance', 'under_1', false],
    ['b_performance', '1_to_3', true],
    ['a_performance', '3_to_5', true]
  ];
  for (const [sales, years, want] of cases) {
    assert.equal(signal.evaluate(rules, { self_assessment: sales, years_in_business: years }).qualified, want, `${sales} / ${years}`);
  }
});

test('missing or unknown answers never qualify, and unknown ones are reported', () => {
  const r = signal.evaluate(rules, { self_assessment: 'B performance', years_in_business: '1_to_3' });
  assert.equal(r.qualified, false);
  assert.deepEqual(r.unknown, ['self_assessment=B performance']);
  assert.equal(signal.evaluate(rules, {}).qualified, false);
});

test('an "any" rule and an "in" rule work too', () => {
  const alt = { questions: rules.questions, qualified: { any: [{ question: 'self_assessment', in: ['1110'] }, { question: 'years_in_business', starts_with: '111' }] } };
  assert.equal(signal.evaluate(alt, { self_assessment: 'a_performance', years_in_business: 'under_1' }).qualified, true);
  assert.equal(signal.evaluate(alt, { self_assessment: 'b_performance', years_in_business: 'over_5' }).qualified, true);
  assert.equal(signal.evaluate(alt, { self_assessment: 'b_performance', years_in_business: '3_to_5' }).qualified, false);
});
