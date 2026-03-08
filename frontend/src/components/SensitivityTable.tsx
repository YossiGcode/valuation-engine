import type { SensitivityResponse } from '../types/financials';

interface SensitivityTableProps {
  data: SensitivityResponse;
  loading: boolean;
  onRecalculate: () => void;
}

export default function SensitivityTable({ data, loading, onRecalculate }: SensitivityTableProps) {
  const { grid, current_wacc, current_tgr, market_price } = data;

  if (grid.length === 0 || grid.some(row => row.length === 0)) {
    return null;
  }

  const tgrValues = grid[0]?.map(cell => cell.tgr) ?? [];
  const waccValues = grid.map(row => row[0]!.wacc);

  const fmt = (v: number) => `$${v.toFixed(0)}`;

  const cellColor = (price: number): string => {
    if (market_price == null) return 'bg-gray-800 text-gray-300';
    return price >= market_price
      ? 'bg-green-900/50 text-green-300'
      : 'bg-red-900/50 text-red-300';
  };

  const isCurrentCell = (wacc: number, tgr: number) =>
    Math.abs(wacc - current_wacc) < 0.0001 && Math.abs(tgr - current_tgr) < 0.0001;

  return (
    <div className="bg-gray-900 p-6 rounded-lg">
      <div className="flex items-center justify-between mb-1">
        <h2 className="text-lg font-semibold text-white">
          Sensitivity Analysis — Implied Share Price
        </h2>
        <button
          onClick={onRecalculate}
          disabled={loading}
          className="text-xs px-3 py-1 rounded bg-gray-800 text-gray-300 hover:bg-gray-700 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {loading ? 'Recalculating…' : 'Recalculate'}
        </button>
      </div>
      <p className="text-xs text-gray-500 mb-4">WACC (rows) × Terminal Growth Rate (columns)</p>

      <div className="overflow-x-auto">
        <table className="border-collapse text-sm">
          <thead>
            <tr>
              <th className="px-3 py-2 text-gray-500 text-xs font-medium text-right">
                WACC \ TGR
              </th>
              {tgrValues.map(g => (
                <th key={g} className="px-3 py-2 text-gray-400 text-xs font-medium text-center">
                  {(g * 100).toFixed(1)}%
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {grid.map((row, ri) => (
              <tr key={waccValues[ri]}>
                <td className="px-3 py-2 text-gray-400 text-xs font-medium text-right">
                  {((waccValues[ri] ?? 0) * 100).toFixed(1)}%
                </td>
                {row.map(cell => (
                  <td
                    key={cell.tgr}
                    className={`px-3 py-2 text-center font-mono text-xs rounded ${cellColor(cell.implied_price)} ${
                      isCurrentCell(cell.wacc, cell.tgr) ? 'ring-2 ring-white font-bold' : ''
                    }`}
                  >
                    {cell.implied_price > 0 ? fmt(cell.implied_price) : '—'}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {market_price == null && (
        <p className="text-xs text-gray-600 mt-3">
          Market price unavailable — cells are not colored.
        </p>
      )}
    </div>
  );
}
