import type { Category, ParamResult, Report } from "./api";
import { gradeOf, levelOf } from "./theme";

export interface ScoreTerm {
  label: string;
  score: number;
  weight: number;
}

export const parameterWeight = (parameter: ParamResult) => parameter.weight ?? parameter.default_weight ?? 0;
export const isAdjustable = (parameter: ParamResult) => parameter.score != null && (parameter.default_weight ?? 0) > 0;

export function categoryTerms(category: Category): ScoreTerm[] {
  return category.params.flatMap((parameter) => {
    const weight = parameterWeight(parameter);
    return parameter.score == null || weight <= 0 ? [] : [{ label: parameter.label, score: parameter.score, weight }];
  });
}

export function overallTerms(categories: Category[]): ScoreTerm[] {
  return categories.flatMap((category) => category.score == null || category.weight <= 0 ? [] :
    [{ label: category.label, score: category.score, weight: Math.round(category.weight * 100) }]);
}

export function weightedTotals(terms: ScoreTerm[]) {
  return terms.reduce((total, term) => ({
    numerator: total.numerator + term.score * term.weight,
    denominator: total.denominator + term.weight,
  }), { numerator: 0, denominator: 0 });
}

function weightedScore(terms: ScoreTerm[]) {
  // Convert known tenths and half-weight units to integers before rounding half-up.
  const total = terms.reduce((sum, term) => sum + Math.round(term.weight * 2), 0);
  if (!total) return null;
  const numerator = terms.reduce((sum, term) => sum + Math.round(term.score * 10) * Math.round(term.weight * 2), 0);
  return Math.floor((2 * numerator + total) / (2 * total)) / 10;
}

export function reweightArea(report: Report, weights: Record<string, number>): Report {
  const changes = Object.fromEntries(report.categories.flatMap((category) => category.params.flatMap((parameter) =>
    isAdjustable(parameter) && weights[parameter.key] != null && weights[parameter.key] !== parameter.default_weight ?
      [[parameter.key, weights[parameter.key]]] : [])));
  if (!Object.keys(changes).length) return report;

  const categories = report.categories.map((category) => {
    if (!category.params.some((parameter) => changes[parameter.key] != null)) return category;
    const params = category.params.map((parameter) => changes[parameter.key] == null ? parameter :
      { ...parameter, weight: changes[parameter.key] });
    const score = weightedScore(categoryTerms({ ...category, params }));
    return { ...category, params, score, grade: gradeOf(score), level: score == null ? null : levelOf(score) };
  });
  const score = weightedScore(overallTerms(categories));
  let scenario = report.scenario;
  if (scenario?.baseline_parameters && scenario.baseline_categories) {
    const { baseline_parameters, baseline_categories } = scenario;
    const baseline = categories.map((category) => {
      const params = category.params.map((parameter) => ({ ...parameter, score: baseline_parameters[parameter.key] ?? null }));
      const score = category.params.some((parameter) => changes[parameter.key] != null &&
        baseline_parameters[parameter.key] != null) ?
        weightedScore(categoryTerms({ ...category, params })) : baseline_categories[category.key] ?? null;
      return { ...category, score };
    });
    scenario = { ...scenario, baseline_score: weightedScore(overallTerms(baseline)) };
  }
  return {
    ...report, categories, scenario,
    overall: { ...report.overall, score, grade: gradeOf(score), level: score == null ? null : levelOf(score) },
    score_adjustment: { weights: changes, default_score: report.overall.score },
  };
}
