import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Layers3, Loader2, MapPin, Search as SearchIcon, X } from "lucide-react";
import { api, type WardHit } from "../lib/api";
import { useStore } from "../lib/store";

interface Place { name: string; sub: string; at: [number, number] }
type SearchItem = ({ kind: "place" } & Place) | ({ kind: "ward" } & WardHit);

const PLACES: Place[] = [
  { name: "Majestic", sub: "Former Dharmambudhi tank", at: [77.5725, 12.9772] },
  { name: "Bellandur", sub: "Lake edge, ORR", at: [77.6765, 12.9265] },
  { name: "Koramangala", sub: "Valley floor", at: [77.6245, 12.9352] },
  { name: "Hebbal", sub: "Lake and flyover", at: [77.591, 13.0358] },
  { name: "HSR Layout", sub: "Former Parangipalya lake", at: [77.6474, 12.9116] },
  { name: "Whitefield", sub: "Tech corridor", at: [77.7499, 12.9698] },
];

export default function Search() {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [debounced, setDebounced] = useState("");
  const [active, setActive] = useState(-1);
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const searchVersion = useRef(0);
  const { analyze, bufferM } = useStore();
  const term = query.trim();
  const lowerTerm = term.toLowerCase();

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(term), 180);
    return () => window.clearTimeout(timer);
  }, [term]);
  useEffect(() => {
    const dismiss = (event: PointerEvent) => {
      if (event.target instanceof Node && !box.current?.contains(event.target)) {
        setOpen(false);
        setActive(-1);
      }
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, []);

  const { data: hits = [], isFetching, isError } = useQuery({
    queryKey: ["wards", debounced], queryFn: ({ signal }) => api.searchWards(debounced, signal),
    enabled: open && !!debounced && debounced === term, staleTime: Infinity,
  });
  const items: SearchItem[] = [
    ...PLACES.filter((p) => p.name.toLowerCase().includes(lowerTerm)).map((p) => ({ kind: "place" as const, ...p })),
    ...(term && debounced === term ? hits.map((w) => ({ kind: "ward" as const, ...w })) : []),
  ];
  const searching = open && !!term && (debounced !== term || isFetching);
  const optionId = (index: number) => "map-search-option-" + index;

  function changeQuery(value: string) {
    ++searchVersion.current;
    setQuery(value);
    setError("");
    setOpening(false);
    setActive(-1);
    setOpen(true);
  }

  async function choose(item: SearchItem) {
    const version = ++searchVersion.current;
    const selection = useStore.getState().aoi;
    setOpen(false);
    setActive(-1);
    setError("");
    setQuery(item.name);
    if (window.matchMedia("(pointer: coarse)").matches) input.current?.blur();
    if (item.kind === "place") {
      setOpening(false);
      analyze({ geometry: { type: "Point", coordinates: item.at }, label: item.name, bufferM });
      return;
    }
    setOpening(true);
    try {
      const ward = await api.ward(item.id);
      if (version === searchVersion.current && selection === useStore.getState().aoi) {
        analyze({ geometry: ward.geometry, label: item.name, bufferM });
      }
    } catch {
      if (version === searchVersion.current) setError("Could not open this ward. Try again.");
    } finally {
      if (version === searchVersion.current) setOpening(false);
    }
  }

  return <div className="search" ref={box}>
    <div className="search-input">
      {searching || opening ? <Loader2 aria-hidden="true" size={16} className="spin" /> : <SearchIcon aria-hidden="true" size={17} />}
      <input id="workspace-search" ref={input} type="text" role="combobox" value={query}
        aria-label="Search wards or places" aria-expanded={open} aria-autocomplete="list" aria-controls={open ? "map-search-results" : undefined}
        aria-activedescendant={open && items[active] ? optionId(active) : undefined}
        placeholder="Search places or wards" autoComplete="off"
        onClick={() => setOpen(true)} onFocus={() => setOpen(true)} onChange={(event) => changeQuery(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape" || event.key === "Tab") {
            if (event.key === "Escape" && open) event.stopPropagation();
            setOpen(false);
            setActive(-1);
            return;
          }
          if ((event.key === "ArrowDown" || event.key === "ArrowUp") && items.length) {
            event.preventDefault();
            const next = event.key === "ArrowDown" ? (active + 1) % items.length :
              (active <= 0 ? items.length - 1 : active - 1);
            setOpen(true);
            setActive(next);
            requestAnimationFrame(() => document.getElementById(optionId(next))?.scrollIntoView({ block: "nearest" }));
          } else if (event.key === "Enter" && open && (items[active] || (term && items[0]))) {
            event.preventDefault();
            void choose(items[active] ?? items[0]);
          }
        }} />
      {query ? <button className="icon-btn search-clear" aria-label="Clear search"
        onClick={() => { changeQuery(""); input.current?.focus(); }}><X size={14} /></button> :
        <kbd className="search-shortcut" aria-hidden="true">/</kbd>}
    </div>
    {error && !open && <p className="search-pop pop-empty" role="alert">{error}</p>}
    {open && <div className="search-pop">
      {searching && <div className="pop-empty" role="status">Looking for wards…</div>}
      {!searching && !items.length && <div className="pop-empty" role="status">{isError ? "Ward search is unavailable." : `No matches for “${term}”`}</div>}
      <div id="map-search-results" role="listbox" aria-label="Places and wards">
        {items.map((item, index) => {
          const Icon = item.kind === "ward" ? Layers3 : MapPin;
          return <div key={item.kind === "ward" ? item.id : item.name} className="search-result" role="option"
            id={optionId(index)} aria-selected={index === active} onClick={() => void choose(item)}>
            <Icon size={17} aria-hidden="true" />
            <span><b>{item.name}</b><small>{item.kind === "ward" ? "Greater Bengaluru ward" : item.sub}</small></span>
          </div>;
        })}
      </div>
    </div>}
  </div>;
}
