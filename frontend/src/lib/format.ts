export const count = (value: number) => new Intl.NumberFormat('en-GB').format(value);

// Financial values stay strings/BigInt. Formatting never computes money in floating point.
export function money(value: string | null | undefined): string {
  if (value == null) return '—';
  if (!/^-?\d+(\.\d{1,2})?$/.test(value)) return '—';
  const negative = value.startsWith('-');
  const [whole, fraction = ''] = value.replace(/^-/, '').split('.');
  const pennies = fraction.padEnd(2, '0').slice(0, 2);
  return `${negative ? '−' : ''}£${new Intl.NumberFormat('en-GB').format(BigInt(whole))}.${pennies}`;
}

export const shortId = (id: string) => `${id.slice(0, 8)}…${id.slice(-6)}`;
export const human = (value: string) => value.toLowerCase().replaceAll('_', ' ');
export function dateTime(value: string | null): string {
  if (!value) return '—';
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value));
}
export const stageLabel: Record<string, string> = {
  queued: 'Waiting for the import worker',
  checking_file: 'Checking the original file',
  reading_workbook: 'Reading the workbook',
  loading_rows: 'Validating and loading rows',
  checking_totals: 'Checking totals and locking the snapshot',
  reusing_snapshot: 'Reusing a saved snapshot',
  complete: 'Import complete',
  failed: 'Import stopped',
};
export const reasonLabel: Record<string, string> = {
  unmatched_cancellation: 'Cancellation without a matched sale',
  unsupported_negative_quantity: 'Negative quantity needs review',
  non_positive_price: 'Zero or negative price',
  invalid_invoice_date: 'Invalid invoice date',
  missing_invoice: 'Missing invoice number',
  missing_stock_code: 'Missing product code',
  invalid_quantity: 'Invalid quantity',
  zero_quantity: 'Zero quantity',
  invalid_price: 'Invalid price',
  unsupported_price_precision: 'Price has more than six decimal places',
  amount_overflow: 'Amount too large',
  missing_customer: 'Missing customer',
  missing_description: 'Missing description',
  cancellation_code: 'Cancellation code',
  negative_quantity: 'Negative quantity',
  unusual_price: 'Unusual price',
  repeated_line_occurrences_beyond_first: 'Repeated source lines',
};
