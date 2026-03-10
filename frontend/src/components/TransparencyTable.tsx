import type { FinancialStatement } from '../types/financials';

interface TransparencyTableProps {
  statement: FinancialStatement;
}

export default function TransparencyTable({
  statement,
}: TransparencyTableProps) {
  const fmtValue = (v: number | null | undefined, metricKey: string = ''): string => {
    if (v == null) return '—';
    const SHARE_KEYS = ['SharesOutstanding', 'EPS_Diluted'];
    if (SHARE_KEYS.includes(metricKey)) {
      if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
      if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
      return v.toLocaleString();
    }
    if (Math.abs(v) >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
    if (Math.abs(v) >= 1e6) return `$${(v / 1e6).toFixed(1)}M`;
    return `$${v.toFixed(2)}`;
  };

  const entries = Object.entries(statement.metrics);
  const metrics = entries.map(([key, metric]) => ({ key, metric }));

  return (
    <div className="bg-gray-900 p-6 rounded-lg">
      <div className="flex items-center mb-4">
        <h2 className="text-lg font-semibold text-white">
          Historical Metrics ({statement.period})
        </h2>
        <span className="ml-2 text-xs bg-gray-800 text-gray-400 px-2 py-0.5 rounded-full font-mono">
          {entries.length}
        </span>
      </div>

      <div className="overflow-x-auto relative after:absolute after:bottom-0 after:left-0 after:right-0 after:h-8 after:bg-gradient-to-t after:from-gray-900 after:to-transparent after:pointer-events-none">
        <table className="min-w-full border-collapse">
          <thead className="sticky top-0 z-10 bg-gray-900">
            <tr className="bg-gray-900">
              <th className="text-left px-4 py-2 text-sm font-medium text-gray-300 border-b">
                Metric
              </th>
              <th className="text-right px-4 py-2 text-sm font-medium text-gray-300 border-b">
                Value
              </th>
              <th className="text-left px-4 py-2 text-sm font-medium text-gray-300 border-b">
                Type
              </th>
              <th className="text-left px-4 py-2 text-sm font-medium text-gray-300 border-b">
                Formula
              </th>
              <th className="text-left px-4 py-2 text-sm font-medium text-gray-300 border-b">
                Source
              </th>
            </tr>
          </thead>
          <tbody>
            {metrics.map(({ key, metric }) => (
              <tr key={key} className="border-b hover:bg-gray-800">
                <td className="px-4 py-2 text-sm text-white font-medium font-mono tabular-nums">
                  {key}
                </td>
                <td className="px-4 py-2 text-sm text-right text-white font-mono tabular-nums">
                  {fmtValue(metric.value, key)}
                </td>
                <td className="px-4 py-2 text-sm">
                  <span
                    className={`inline-block px-2 py-1 rounded text-xs font-medium ${
                      metric.type === 'reported'
                        ? 'bg-blue-900/40 text-blue-300'
                        : metric.type === 'calculated'
                          ? 'bg-green-900/40 text-green-300'
                          : 'bg-yellow-900/40 text-yellow-300'
                    }`}
                  >
                    {metric.type}
                  </span>
                </td>
                <td className="px-4 py-2 text-xs text-gray-500 font-mono hover:text-blue-300">
                  {metric.formula_string ?? '—'}
                </td>
                <td className="px-4 py-2 text-xs text-gray-600">
                  {metric.source_tags?.join(', ') ?? '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
