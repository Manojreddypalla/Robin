import { rpc } from '../transport';

export interface SearchResponse {
  data: { url: string; title?: string; markdown?: string }[];
}

// This replaces only upstream's Firecrawl transport. Discovery and inspected
// content are supplied by Robin, retaining local/offline and provider policies.
export default class FirecrawlPort {
  constructor(_options: { apiKey: string; apiUrl?: string }) {}
  async search(query: string, options: object): Promise<SearchResponse> {
    return rpc('search', { query, options });
  }
}
