import { useState } from 'react';

interface TickerSearchProps {
  onSearch: (ticker: string, fiscalYear: number) => void;
  loading?: boolean;
}

export default function TickerSearch({ onSearch, loading = false }: TickerSearchProps) {
  const [ticker, setTicker] = useState('');
  const [fiscalYear, setFiscalYear] = useState(2024);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (ticker.trim()) {
      onSearch(ticker.toUpperCase(), fiscalYear);
    }
  };

  const handleTickerChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setTicker(e.target.value.toUpperCase());
  };

  return (
    <form onSubmit={handleSubmit} className="bg-gray-900 p-6 rounded-lg">
      <div className="space-y-4">
        <div>
          <label className="block text-sm font-medium text-gray-300 mb-1">
            Ticker Symbol
          </label>
          <input
            type="text"
            value={ticker}
            onChange={handleTickerChange}
            placeholder="e.g., AAPL"
            aria-label="Stock ticker symbol"
            className="w-full px-3 py-2 bg-gray-900 text-white border border-gray-700 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm"
          />
        </div>

        <div>
          <label className="block text-sm font-medium text-gray-300 mb-1">
            Fiscal Year
          </label>
          <select
            value={fiscalYear}
            onChange={(e) => setFiscalYear(parseInt(e.target.value))}
            aria-label="Fiscal year"
            className="w-full bg-gray-900 border border-gray-700 rounded-md px-3 py-2 text-white focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm"
          >
            <option value={2022} className="bg-gray-900 text-white">2022</option>
            <option value={2023} className="bg-gray-900 text-white">2023</option>
            <option value={2024} className="bg-gray-900 text-white">2024</option>
          </select>
        </div>

        <button
          type="submit"
          disabled={loading}
          className="w-full bg-blue-600 hover:bg-blue-700 text-white font-medium py-2 px-4 rounded-md transition disabled:bg-gray-700 disabled:text-gray-500 disabled:cursor-not-allowed"
        >
          {loading ? (
            <>
              <svg
                className="animate-spin inline mr-1.5 w-3 h-3 text-white"
                xmlns="http://www.w3.org/2000/svg"
                fill="none"
                viewBox="0 0 24 24"
              >
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8z" />
              </svg>
              Fetching from SEC EDGAR... (first load ~10s)
            </>
          ) : (
            'Search'
          )}
        </button>
      </div>
    </form>
  );
}
