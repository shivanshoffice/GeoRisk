import type { ParamResult, Report } from "../lib/api";
import { categoryTerms, isAdjustable, overallTerms, parameterWeight, weightedTotals, type ScoreTerm } from "../lib/areaScoring";

const operands = new Intl.NumberFormat("en", { maximumFractionDigits: 6, useGrouping: false });
export const formatOperand = (value: number) => operands.format(value);
const points = (score: number | null) => score == null ? "No score" : `${score.toFixed(1)} / 100`;

export function WeightCalculation({ terms, score }: { terms: ScoreTerm[]; score: number | null }) {
  const { numerator, denominator } = weightedTotals(terms);
  if (!denominator) return <p className="score-formula">No scored inputs with a positive weight.</p>;
  return <p className="score-formula">
    {formatOperand(numerator)} weighted points ÷ {formatOperand(denominator)} total weight = <strong>{points(score)}</strong>
  </p>;
}

export function ParameterCalculation({ parameter }: { parameter: ParamResult }) {
  const { good, bad, score, scoring_value: value } = parameter;
  if (score == null) {
    const reason = good == null || bad == null ? "This indicator is informational." :
      parameter.provenance === "synthetic" && !parameter.session_input ? "Synthetic baseline data is excluded." :
      "No usable value was available for this area.";
    return <p className="score-formula">{reason}</p>;
  }
  if (value == null || good == null || bad == null) return null;
  const unit = parameter.unit ? ` (${parameter.unit})` : "";
  return <div className="score-formula">
    <p>Value used{unit} {formatOperand(value)}. The 0-point threshold is {formatOperand(good)} and the 100-point threshold is {formatOperand(bad)}.</p>
    <p>({formatOperand(value)} − ({formatOperand(good)})) ÷ ({formatOperand(bad)} − ({formatOperand(good)})) × 100, limited to 0–100 = <strong>{points(score)}</strong></p>
  </div>;
}

export default function AreaScoring({ report, onWeight, onReset }: {
  report: Report;
  onWeight: (key: string, value: number) => void;
  onReset: () => void;
}) {
  const overall = overallTerms(report.categories);
  const overallWeight = weightedTotals(overall).denominator;
  const firstCategory = report.categories.find((category) => category.params.some(isAdjustable));
  return <section className="area-scoring" aria-label="Area scoring">
    <div className="score-live">
      <h3>Overall score</h3>
      <output aria-label="Overall area score">{points(report.overall.score)}</output>
      {report.score_adjustment && <small>Default {points(report.score_adjustment.default_score)}</small>}
    </div>
    <details className="score-calculation" open>
      <summary>How the overall score is calculated</summary>
      <p className="score-formula">Multiply each category score by its model weight and divide their sum by the total weight of scored categories.</p>
      <dl className="score-term-list">
        {overall.map((term) => <div key={term.label}>
          <dt>{term.label}</dt><dd>{formatOperand(term.score)} × {term.weight}</dd>
        </div>)}
      </dl>
      <WeightCalculation terms={overall} score={report.overall.score} />
    </details>
    <p>Sliders change an indicator’s share within its category. A weight of zero excludes it from the calculation.</p>
    <button className="btn ghost sm" disabled={!report.score_adjustment} onClick={onReset}>Reset parameter weights</button>
    {report.categories.map((category) => {
      const adjustable = category.params.filter(isAdjustable);
      const terms = categoryTerms(category);
      const { denominator } = weightedTotals(terms);
      const categoryShare = overallWeight && category.score != null ? Math.round(category.weight * 100) / overallWeight : 0;
      return <details key={category.key} className="score-category" open={category.key === firstCategory?.key}>
        <summary>{category.label}<strong>{points(category.score)}</strong></summary>
        <WeightCalculation terms={terms} score={category.score} />
        {!adjustable.length && <p className="muted small">No indicators contributed to this category.</p>}
        {adjustable.map((parameter) => {
          const weight = parameterWeight(parameter);
          const share = denominator ? weight / denominator * 100 : 0;
          return <div className="score-parameter" key={parameter.key}>
            <label><span>{parameter.label}</span><output>{formatOperand(weight)}</output>
              <input type="range" min={0} max={10} step={0.5} value={weight} aria-label={parameter.label + " weight"}
                onChange={(event) => onWeight(parameter.key, Number(event.target.value))} />
            </label>
            <small className="small">{points(parameter.score)} · {share.toFixed(1)}% of category weight · {(share * categoryShare).toFixed(1)}% of overall weight
              {parameter.weight != null && ` · Default ${parameter.default_weight}`}</small>
            <details>
              <summary>How this indicator was scored</summary>
              {parameter.derivation && <p className="score-formula">{parameter.derivation}</p>}
              {parameter.aggregation && <p className="score-formula">Aggregation for this area uses the {parameter.aggregation}.</p>}
              <ParameterCalculation parameter={parameter} />
              <p className="score-formula">Weighted points {parameter.score?.toFixed(1)} × {formatOperand(weight)} = {formatOperand((parameter.score ?? 0) * weight)}</p>
            </details>
          </div>;
        })}
      </details>;
    })}
  </section>;
}
