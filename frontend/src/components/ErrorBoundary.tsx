import { Component, type ReactNode } from "react"

interface State {
  error: Error | null
}

/** 页面渲染出错时显示错误内容，而不是整页空白 */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <div className="mx-auto flex max-w-3xl flex-col gap-3 p-6">
        <h1 className="text-lg font-semibold">页面出错了</h1>
        <p className="text-sm text-muted-foreground">
          刷新页面重试；如果一直出现，把下面的内容发给开发者。
        </p>
        <pre className="overflow-auto rounded-md border bg-card p-3 text-xs whitespace-pre-wrap">
          {error.message}
          {"\n"}
          {error.stack}
        </pre>
        <button
          className="self-start text-sm text-strategy underline"
          onClick={() => this.setState({ error: null })}
        >
          再试一次
        </button>
      </div>
    )
  }
}
