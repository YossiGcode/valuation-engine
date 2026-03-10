import type { CompsResponse } from '../types/financials';

interface CompsPanelProps {
  comps: CompsResponse | null;
  loading: boolean;
}

export default function CompsPanel({ comps, loading }: CompsPanelProps) {
  // Loading skeleton (matches SensitivityTable container pattern)
  if (loading && !comps) {
    return (
      <div className="bg-gray-900 p-6 rounded-lg">
        <div className="h-4 bg-gray-800 rounded-md animate-pulse mb-2 w-48" />
        <div className="h-24 bg-gray-800 rounded-md animate-pulse" />
      </div>
    );
  }

  if (!comps) return null;

  const fmt = (v: number | null, decimals = 1): string =>
    v === null ? 'N/A' : v.toFixed(decimals) + 'x';

  // Color signal: green = DCF-implied > trailing (underpriced), red = overpriced, gray = N/A
  const dcfColor = (trailing: number | null, implied: number | null): string => {
    if (trailing === null || implied === null) return 'text-gray-400';
    return implied > trailing ? 'text-green-400' : 'text-red-400';
  };

  const cards = [
    {
      label: 'EV/EBITDA',
      trailing: comps.ev_ebitda,
      implied: comps.dcf_implied_ev_ebitda,
    },
    {
      label: 'P/E',
      trailing: comps.pe,
      implied: comps.dcf_implied_pe,
    },
    {
      label: 'EV/Revenue',
      trailing: comps.ev_revenue,
      implied: comps.dcf_implied_ev_revenue,
    },
  ];

  return (
    <div className="bg-gray-900 p-6 rounded-lg">
      <h2 className="text-lg font-semibold text-white mb-1">Trading Multiples</h2>
      <p className="text-xs text-gray-500 mb-4">
        Trailing (market) vs. DCF-implied — {comps.ticker} FY{comps.fiscal_year}
      </p>

      <div className="grid grid-cols-3 gap-4">
        {cards.map(({ label, trailing, implied }) => (
          <div key={label} className="bg-gray-800 rounded-lg p-4">
            <p className="text-xs text-gray-400 mb-2">{label}</p>

            {/* Trailing value — prominent */}
            <p className="text-2xl font-mono font-semibold text-white mb-1">
              {fmt(trailing)}
            </p>

            {/* DCF-implied value — smaller, color-coded */}
            <div className="flex items-center gap-1">
              <span className="text-xs text-gray-500">DCF implied</span>
              <span className={`text-sm font-mono font-medium ${dcfColor(trailing, implied)}`}>
                {fmt(implied)}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
