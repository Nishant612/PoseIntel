/** Share only unresolved reads. Never retain a settled value or failure. */
export class InFlight<T> {
  private pending = new Map<string, Promise<T>>();

  read(key: string, load: () => PromiseLike<T>): Promise<T> {
    const existing = this.pending.get(key);
    if (existing) return existing;
    const result = Promise.resolve()
      .then(load)
      .finally(() => {
        if (this.pending.get(key) === result) this.pending.delete(key);
      });
    this.pending.set(key, result);
    return result;
  }

  invalidate() {
    this.pending.clear();
  }
}
