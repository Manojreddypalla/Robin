import { deepResearch, writeFinalReport } from '../vendor/dzhng/deep-research';
import { emit, input } from './transport';

try {
  const request = await input;
  if (typeof request.query !== 'string' || request.query.length > 20000 ||
      !Number.isInteger(request.depth) || request.depth < 1 || request.depth > 4 ||
      !Number.isInteger(request.breadth) || request.breadth < 1 || request.breadth > 3) {
    throw new Error('Invalid bounded research request.');
  }
  emit({ type: 'engine', name: 'dzhng/deep-research', commit: '1f8f3e285bbc23e80b98a66a64effab9069f3ad4' });
  const result = request.finalizeOnly ? {
    learnings: request.learnings || [], visitedUrls: request.visitedUrls || [],
  } : await deepResearch({
    query: request.query,
    breadth: request.breadth,
    depth: request.depth,
    learnings: request.learnings || [],
    visitedUrls: request.visitedUrls || [],
    onProgress: progress => emit({ type: 'progress', progress }),
  });
  emit({ type: 'research_complete', ...result });
  if (!result.learnings.length || !result.visitedUrls.length) {
    emit({ type: 'result', ...result, report: '', partial: true });
  } else {
    try {
      const report = await writeFinalReport({ prompt: request.query, ...result });
      emit({ type: 'result', ...result, report, partial: false });
    } catch {
      emit({ type: 'result', ...result, report: '', partial: true });
    }
  }
  process.exit(0);
} catch (error) {
  emit({ type: 'error', error: error instanceof Error ? error.message : 'Research worker failed.' });
  process.exit(1);
}
