/**
 * Crypto wallets published on /donate.
 *
 * One card per address. Every network on a card must accept every token listed
 * for that network, and the address must be one the donor can verify in their
 * wallet before they send. Do not add a network that is missing either USDT or
 * USDC, and do not add a coin the wallet does not actually receive.
 */

export type DonateToken = "BTC" | "ETH" | "BNB" | "SOL" | "USDT" | "USDC";

export interface DonateNetwork {
  name: string;
  standard: string;
  tokens: DonateToken[];
  /** Extra caution shown under the network name, if any. */
  note?: string;
}

export interface CryptoWallet {
  id: "btc" | "evm" | "solana";
  label: string;
  address: string;
  networks: DonateNetwork[];
}

export const CRYPTO_WALLETS: CryptoWallet[] = [
  {
    id: "btc",
    label: "Bitcoin",
    address: "bc1q73lnld3ltknr375de7w04a2s2wsqnz33s7egm5",
    networks: [{ name: "Bitcoin", standard: "Native SegWit", tokens: ["BTC"] }],
  },
  {
    id: "evm",
    label: "Ethereum, BNB Smart Chain, Polygon and Arbitrum",
    address: "0x311fcb30e2add44195673fF5DE9380370DeA4385",
    networks: [
      { name: "Ethereum", standard: "ERC-20", tokens: ["ETH", "USDT", "USDC"] },
      { name: "BNB Smart Chain", standard: "BEP-20", tokens: ["BNB", "USDT", "USDC"] },
      {
        name: "Polygon",
        standard: "Polygon PoS",
        tokens: ["USDT", "USDC"],
        note: "Send native USDC, not bridged USDC.e.",
      },
      {
        name: "Arbitrum One",
        standard: "Arbitrum",
        tokens: ["USDT", "USDC"],
        note: "Send native USDC, not bridged USDC.e.",
      },
    ],
  },
  {
    id: "solana",
    label: "Solana",
    address: "H2WzQMY66zJBPU1vwcqGqTS98rmxaoHa9eKJiVcSpaWn",
    networks: [{ name: "Solana", standard: "SPL", tokens: ["SOL", "USDT", "USDC"] }],
  },
];
