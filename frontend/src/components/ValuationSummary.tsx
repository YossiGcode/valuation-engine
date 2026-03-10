import type { DCFOutput } from '../types/financials';

interface ValuationSummaryProps {
  output: DCFOutput;
}

export default function ValuationSummary({ output }: ValuationSummaryProps) {
  const formatCurrency = (value: number) => {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  };

  return (
    <div className="bg-gray-900 p-6 rounded-lg transition duration-150" aria-live="polite">
      <h2 className="text-lg font-semibold text-white mb-6">
        Valuation Summary
      </h2>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Implied Share Price - Prominent */}
        <div className="md:col-span-2 bg-gray-800 p-6 rounded-lg border-2 border-gray-700 ring-1 ring-blue-600/40">
          <p className="text-sm font-medium text-blue-400 mb-2">
            Implied Share Price
          </p>
          <p className="text-4xl font-bold text-white">
            {formatCurrency(output.implied_share_price)}
          </p>
          {output.input_assumptions.market_price != null && (
            (() => {
              const premium = ((output.implied_share_price - output.input_assumptions.market_price!) / output.input_assumptions.market_price!) * 100;
              return (
                <p className={premium >= 0 ? 'text-green-400 text-sm mt-2' : 'text-red-400 text-sm mt-2'}>
                  {premium >= 0 ? '+' : ''}{premium.toFixed(1)}% vs ${output.input_assumptions.market_price!.toFixed(2)}
                </p>
              );
            })()
          )}
        </div>

        {/* Enterprise Value */}
        <div className="bg-gray-800 p-4 rounded-lg">
          <p className="text-sm font-medium text-gray-400 mb-1">
            Enterprise Value
          </p>
          <p className="text-2xl font-bold text-white">
            {formatCurrency(output.enterprise_value)}
          </p>
        </div>

        {/* Equity Value */}
        <div className="bg-gray-800 p-4 rounded-lg">
          <p className="text-sm font-medium text-gray-400 mb-1">
            Equity Value
          </p>
          <p className="text-2xl font-bold text-white">
            {formatCurrency(output.equity_value)}
          </p>
        </div>

        {/* Terminal Value */}
        <div className="bg-gray-800 p-4 rounded-lg">
          <p className="text-sm font-medium text-gray-400 mb-1">
            Terminal Value
          </p>
          <p className="text-xl font-bold text-white">
            {formatCurrency(output.terminal_value)}
          </p>
        </div>

        {/* Terminal Value Multiple */}
        <div className="bg-gray-800 p-4 rounded-lg">
          <p className="text-sm font-medium text-gray-400 mb-1">
            Terminal Value Multiple
          </p>
          <p className="text-xl font-bold text-white">
            {output.terminal_value_multiple.toFixed(2)}x
          </p>
        </div>

        {/* Net Debt */}
        <div className="bg-gray-800 p-4 rounded-lg">
          <p className="text-sm font-medium text-gray-400 mb-1">
            {output.net_debt < 0 ? 'Net Cash' : 'Net Debt'}
          </p>
          <p className={output.net_debt < 0 ? 'text-xl font-bold text-green-400' : 'text-xl font-bold text-white'}>
            {output.net_debt < 0
              ? `(${(Math.abs(output.net_debt) / 1e9).toFixed(1)}B)`
              : `${(output.net_debt / 1e9).toFixed(1)}B`
            }
          </p>
        </div>
      </div>
    </div>
  );
}
