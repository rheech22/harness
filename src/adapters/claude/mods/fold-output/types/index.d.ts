declare module 'claude-code' {
  interface PluginState {
    'fold-output': {
      isOpen: StateFamily<boolean>
      ms: StateFamily<number>
    }
  }
}
