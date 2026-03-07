import { useState, useEffect } from 'react';

export function useDebounce<T>(value: T, delay: number): T {
  const [debouncedValue, setDebouncedValue] = useState<T>(value);
  useEffect(() => {
    const handler = setTimeout(() => setDebouncedValue(value), delay);
    return () => clearTimeout(handler);
  }, [value, delay]);
  return debouncedValue;
}

// Usage pattern in Dashboard component:
// const debouncedAssumptions = useDebounce(assumptions, 400);
// useEffect(() => { runDCF(ticker, debouncedAssumptions) }, [debouncedAssumptions]);
