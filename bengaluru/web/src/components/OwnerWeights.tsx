interface Props {
  groups: Record<string, string>;
  weights: Record<string, number>;
  onChange: (key: string, value: number) => void;
  onReset: () => void;
}

export default function OwnerWeights({ groups, weights, onChange, onReset }: Props) {
  const enabled = Object.values(weights).filter((weight) => weight > 0).length;
  return <div className="corridor-weights" role="group" aria-label="Owner weights">
    {Object.entries(groups).map(([key, label]) => <label key={key}>
      <span>{label}</span><output>{weights[key]}</output>
      <input aria-label={label + " weight"} type="range" min={enabled === 1 && weights[key] > 0 ? 1 : 0} max={100}
        value={weights[key]} onChange={(event) => onChange(key, +event.target.value)} />
    </label>)}
    <button className="btn ghost sm" onClick={onReset}>Reset weights</button>
  </div>;
}
