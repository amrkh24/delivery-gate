# .NET section

The core checklist is stack-agnostic. This file is the .NET detail behind items 11–19, 22, 26 and 27: what actually goes wrong in C# code, how to spot it, and what evidence to bring back.

Use it as a lookup. If the change is not .NET, skip this file and keep the core items as they are.

## Start with real build and test output

Item 26 is the one agents most often fake. Get the artifacts before reviewing anything else.

```bash
dotnet --info                     # SDK and runtime the evidence was produced on
dotnet build -c Release -warnaserror:false -v minimal
dotnet test --logger "console;verbosity=normal"
dotnet format --verify-no-changes # only where the project already enforces formatting
```

Record: the SDK version, the build exit code, the count of new warnings against the previous run, the test counts (passed / failed / skipped), and the names of any skipped test. "It compiles in my head" is not a result. If the SDK or the database is not available in the environment, that is `NOT RUN` with the reason, and a critical item in `NOT RUN` holds the delivery.

Watch for a build that passes only because a project was excluded, a test project failed to load, or `TreatWarningsAsErrors` was turned off in the same change. Those are findings, not clean builds.

## Async, the way it fails

- **Blocking on async.** `.Result`, `.Wait()`, `.GetAwaiter().GetResult()` on a task that resumes on a captured context deadlocks on UI and classic ASP.NET. In a library it starves the thread pool under load. The fix is async all the way up the chain, not a `Task.Run` wrapper around it.
- **`async void`.** Only event handlers, and only with a `try`/`catch` inside, because nothing outside can observe the exception. Everything else returns `Task`.
- **Fire and forget.** `_ = DoWorkAsync();` without a handler drops exceptions and outlives the request. If it must be background work, it needs an owner, a lifetime and a failure path.
- **Cancellation.** A public async API that can run long takes a `CancellationToken` and passes it to every await it makes. Swallowing `OperationCanceledException` and returning a normal result hides a cancelled operation from the caller.
- **`ConfigureAwait(false)`.** In library code it avoids capturing a context. In app code with a UI or request context, it is a decision, not a reflex. What matters for review is that the choice is consistent in the file.
- **`Task.WhenAll`.** One failing task still leaves the others running. Decide whether to cancel the rest and record the decision. Aggregate exceptions rather than letting the first one escape silently.

Evidence: each async entry point, the cancellation path it exposes, and a test that cancellation actually cancels.

## DI lifetimes

- A singleton that takes a scoped dependency captures it for the process lifetime. In ASP.NET Core this usually surfaces as a `DbContext` shared across requests, which fails under concurrency rather than in a single-user test.
- `DbContext` is not thread-safe. Two `Task`s touching one context produce intermittent `InvalidOperationException` and corrupted change tracking.
- `HttpClient` created per call exhausts sockets under load. Use `IHttpClientFactory`, and set a timeout and a handler lifetime deliberately.
- A singleton with mutable state is shared state. If it is not thread-safe, that is a critical finding even when it "works" in testing.

Evidence: the registration lines, the consumer that proves the lifetime holds, and for a singleton, the thread-safety argument.

## Disposal

- `using` for `IDisposable`, `await using` for `IAsyncDisposable`. Manual `Dispose()` at the end of a method is skipped on every exception path.
- Event subscriptions on long-lived publishers keep the subscriber alive. Unsubscribe, or use a weak pattern.
- A `CancellationTokenSource` is disposable. A static one never resets its token.
- Timers, file watchers and `HttpResponseMessage` all need disposal.

Evidence: disposal location per owned resource, and for anything long-lived, the code path that releases it.

## EF Core and data access

- **N+1.** Iterating a list and touching a navigation property inside the loop issues one query per row. `Include`, projection or a single explicit join fixes it.
- **Over-fetching.** `Include` on a large graph for a screen that shows three columns. Project into a DTO instead.
- **Client evaluation.** Anything EF cannot translate either throws or, in older versions, silently runs in memory. Filter and page in the database, not after `ToList()`.
- **`AsNoTracking`.** Read-only queries should not pay for change tracking. Absence is a note, not a bug; presence on data that is then modified is a bug.
- **Migrations.** Review the generated migration, not just the model. Check the default value for a new non-nullable column on a populated table, index changes on large tables, and whether the down migration actually restores the prior state.
- **Transactions.** Two saves that must agree need one transaction and a documented failure path.
- **Concurrency.** Optimistic concurrency needs a row version or equivalent, plus handling for the conflict, not a retry loop that hides it.

Evidence: the query before and after, the migration name with the data it runs against, and the concurrency test where one exists.

## ASP.NET Core

- **Middleware order** decides behaviour: exception handling outermost, then HTTPS redirection, routing, authentication, authorization, endpoints. A misplaced `UseAuthorization` before `UseAuthentication` silently authorizes anonymous callers.
- **Model validation.** `[ApiController]` returns 400 automatically; elsewhere, check `ModelState` yourself. Validation on the DTO, not on the entity that gets saved.
- **Authorization.** An attribute on the controller is not a check on the action's data. Verify the row belongs to the caller, server-side, for every read and write.
- **Anti-forgery.** State-changing form posts need the token; APIs with cookie auth need the same protection.
- **Status codes.** 401 versus 403, 404 instead of 500 for a missing row, 409 for a conflict. A wrong code is a client bug in production.
- **Request limits.** Upload and body size limits configured deliberately, not left at the framework default that fails at 30 MB.
- **Over-posting.** Binding a request straight to an entity lets a caller set fields it should not. Bind to a DTO and map explicitly.

Evidence: the pipeline order as configured, and for each new action, the authorization check and the test that an unauthorized caller is refused.

## Blazor, MAUI and desktop

- UI updates happen on the UI thread or the renderer's dispatcher. `InvokeAsync` in Blazor, `Dispatcher` in MAUI and WPF.
- `StateHasChanged` is not a fix for a missing `await`; it hides the ordering problem.
- Blazor Server holds component state on the server per circuit. A static field shared across users is a data leak.
- In WPF and WinForms, a background thread touching a control throws or corrupts layout. Marshal it.
- Dispose components and detach handlers when a page or window closes.

Evidence: the dispatch point for each cross-thread update, and a run step showing the UI updating from a background operation.

## Exceptions

- `throw ex;` resets the stack trace. `throw;` preserves it.
- An empty `catch` is a swallowed failure. Log or rethrow, and never both silently.
- Catch the specific exception you can handle. A blanket `catch (Exception)` at the top of a request is a boundary, not a pattern for every method.
- Do not use exceptions for expected outcomes such as "not found" or "invalid input". Return a result.
- `finally` or `using` for cleanup that must run.

Evidence: the catch sites and what each one does with the exception, plus one test showing the failure path produces the intended user message and log entry.

## API compatibility

- New required parameter on a public method: breaking for every caller. Prefer an overload or a default.
- Changing a return type, a property type, or a nullable annotation is breaking for consumers even when it compiles locally.
- Mark removed or replaced members `[Obsolete]` with a message that names the replacement, and keep them for a release.
- Serialization changes (property names, enum as string versus number) break clients without a compile error anywhere.

Evidence: the consumer list for the changed surface, and the compatibility decision for each.

## Performance specifics worth checking

- Allocations in a hot path: string concatenation in a loop, `ToList()` on a query you only iterate, LINQ re-enumerated because the source is a deferred query.
- Boxing a value type into `object` or an interface in a tight loop.
- `Any()` instead of `Count() > 0` when only existence matters; `First()` versus `Single()` chosen by what the data guarantees.
- Async over sync wrappers that add a state machine and no concurrency.
- `Span<T>` and `Memory<T>` where buffer slicing matters, and not everywhere else.

Evidence: a measurement for any claimed performance change, or an explicit statement that the risk was judged low and why.

## Security in .NET, concretely

- **SQL.** Parameterized commands or EF. String concatenation with user input is critical even when it is "only an internal screen".
- **Path traversal.** `Path.GetFullPath` the combined path, then check it starts with the allowed root. `..` in a filename is not the only shape of this attack.
- **Secrets.** `dotnet user-secrets` in development, environment variables or a vault in production. A connection string in `appsettings.json` committed to the repo is a finding.
- **Deserialization.** `BinaryFormatter` is gone for good reason. Untrusted JSON into a type with side-effecting setters is a finding.
- **Hashing.** `PasswordHasher<T>` or a current KDF. `MD5` or a single round of `SHA256` for a password is critical.
- **Logging.** Do not log tokens, connection strings, national IDs or full request bodies. Structured logging with named properties, and the level chosen deliberately.

Evidence: the scan or grep result for secrets, and the location of each authorization and validation check.
