import type { DCFAssumptions } from '../types/financials';

interface AssumptionsPanelProps {
  assumptions: DCFAssumptions;
  onChange: (assumptions: DCFAssumptions) => void;
  loading?: boolean;
}

export default function AssumptionsPanel({
  assumptions,
  onChange,
  loading = false,
}: AssumptionsPanelProps) {
  const handleChange = (field: keyof DCFAssumptions, value: number | null) => {
    onChange({
      ...assumptions,
      [field]: value,
    });
  };

  const fmtShares = (v: number): string => {
    if (v >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
    if (v >= 1e6) return `${(v / 1e6).toFixed(0)}M`;
    return v.toLocaleString();
  };

  return (
    <div className="bg-gray-900 p-6 rounded-lg border-t-2 border-t-blue-600">
      <div>
        <h2 className="text-lg font-semibold text-white">
          DCF Assumptions
        </h2>
        {loading && (
          <span className="ml-2 flex items-center text-xs text-blue-300 mt-2">
            <span className="inline-block w-1.5 h-1.5 rounded-full bg-blue-300 animate-pulse mr-1.5" />
            Recalculating…
          </span>
        )}
      </div>

      <div className="space-y-4 mt-4">
        {/* Revenue Growth Rate */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            Revenue Growth Rate: {(assumptions.revenue_growth_rate * 100).toFixed(1)}%
          </label>
          <input
            type="range"
            min="0"
            max="1"
            step="0.01"
            value={assumptions.revenue_growth_rate}
            onChange={(e) =>
              handleChange('revenue_growth_rate', parseFloat(e.target.value))
            }
            className="w-full accent-blue-500"
          />
        </div>

        {/* Revenue Growth Terminal */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            Revenue Growth Terminal: {(assumptions.revenue_growth_terminal * 100).toFixed(2)}%
          </label>
          <input
            type="range"
            min="0"
            max="0.03"
            step="0.001"
            value={assumptions.revenue_growth_terminal}
            onChange={(e) =>
              handleChange('revenue_growth_terminal', parseFloat(e.target.value))
            }
            className="w-full accent-blue-500"
          />
        </div>

        {/* EBIT Margin Base */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            EBIT Margin Base:{' '}
            {assumptions.ebit_margin_base !== null
              ? `${(assumptions.ebit_margin_base * 100).toFixed(1)}%`
              : 'auto from history'}
          </label>
          <input
            type="range"
            min="0"
            max="1"
            step="0.01"
            value={assumptions.ebit_margin_base ?? 0}
            onChange={(e) =>
              handleChange('ebit_margin_base', parseFloat(e.target.value))
            }
            className="w-full accent-blue-500"
          />
          <p className="text-xs text-gray-500 mt-1">
            {assumptions.ebit_margin_base === null
              ? 'Will auto-seed from historical data'
              : ''}
          </p>
        </div>

        {/* EBIT Margin Terminal */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            EBIT Margin Terminal: {(assumptions.ebit_margin_terminal * 100).toFixed(1)}%
          </label>
          <input
            type="range"
            min="0"
            max="1"
            step="0.01"
            value={assumptions.ebit_margin_terminal}
            onChange={(e) =>
              handleChange('ebit_margin_terminal', parseFloat(e.target.value))
            }
            className="w-full accent-blue-500"
          />
        </div>

        {/* Tax Rate */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            Tax Rate: {(assumptions.tax_rate * 100).toFixed(1)}%
          </label>
          <input
            type="range"
            min="0"
            max="1"
            step="0.01"
            value={assumptions.tax_rate}
            onChange={(e) => handleChange('tax_rate', parseFloat(e.target.value))}
            className="w-full accent-blue-500"
          />
        </div>

        {/* WACC */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            WACC: {(assumptions.wacc * 100).toFixed(1)}%
          </label>
          <input
            type="range"
            min="0"
            max="1"
            step="0.01"
            value={assumptions.wacc}
            onChange={(e) => handleChange('wacc', parseFloat(e.target.value))}
            className="w-full accent-blue-500"
          />
        </div>

        {/* DNA Percent Revenue */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            DNA % of Revenue: {(assumptions.dna_percent_revenue * 100).toFixed(2)}%
          </label>
          <input
            type="range"
            min="0"
            max="0.1"
            step="0.001"
            value={assumptions.dna_percent_revenue}
            onChange={(e) =>
              handleChange('dna_percent_revenue', parseFloat(e.target.value))
            }
            className="w-full accent-blue-500"
          />
        </div>

        {/* CapEx Percent Revenue */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            CapEx % of Revenue: {(assumptions.capex_percent_revenue * 100).toFixed(2)}%
          </label>
          <input
            type="range"
            min="0"
            max="0.1"
            step="0.001"
            value={assumptions.capex_percent_revenue}
            onChange={(e) =>
              handleChange('capex_percent_revenue', parseFloat(e.target.value))
            }
            className="w-full accent-blue-500"
          />
        </div>

        {/* NWC Percent Revenue */}
        <div className="border-b border-gray-800/50 pb-4">
          <label className="block text-sm font-medium text-gray-300 mb-1">
            NWC % of Revenue: {(assumptions.nwc_percent_revenue * 100).toFixed(2)}%
          </label>
          <input
            type="range"
            min="0"
            max="0.1"
            step="0.001"
            value={assumptions.nwc_percent_revenue}
            onChange={(e) =>
              handleChange('nwc_percent_revenue', parseFloat(e.target.value))
            }
            className="w-full accent-blue-500"
          />
        </div>

        {/* Shares Outstanding */}
        <div className="border-b border-gray-800/50 pb-4">
          <label
            className={`block text-sm font-medium mb-1 ${
              assumptions.shares_outstanding === 0
                ? 'text-red-400'
                : 'text-gray-300'
            }`}
          >
            Shares Outstanding: {fmtShares(assumptions.shares_outstanding)}
          </label>
          <input
            type="number"
            value={assumptions.shares_outstanding}
            onChange={(e) =>
              handleChange('shares_outstanding', parseFloat(e.target.value) || 0)
            }
            className={`w-full px-3 py-2 bg-gray-900 border rounded-md focus:outline-none focus:ring-2 text-white ${
              assumptions.shares_outstanding === 0
                ? 'border-red-500 focus:ring-red-500'
                : 'border-gray-700 focus:ring-blue-500'
            }`}
            step="0.01"
          />
          {assumptions.shares_outstanding === 0 && (
            <p className="text-xs text-red-400 mt-1">
              Shares outstanding is required (must be &gt; 0)
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
