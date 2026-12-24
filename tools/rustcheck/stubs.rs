impl<T> Vec<T> {
    fn new() -> Vec<T>;
    fn with_capacity(capacity: usize) -> Vec<T>;
    fn from_array<const N>(values: T) -> Vec<T>;
    fn push(&mut self, value: T);
    fn pop(&mut self) -> Option<T>;
    fn insert(&mut self, index: usize, value: T);
    fn remove(&mut self, index: usize) -> T;
    fn truncate(&mut self, len: usize);
    fn clear(&mut self);
    fn retain(&mut self, predicate: FnMut(&T) -> bool);
    fn into_iter(self) -> Iter<T>;
    fn extend<I>(&mut self, values: I) where I: IntoIterator<T>;
    fn as_slice(&self) -> &[T];
    fn drain_all(&mut self) -> Iter<T>;
}
impl<T> [T] {
    fn len(&self) -> usize;
    fn is_empty(&self) -> bool;
    fn iter(&self) -> Iter<&T>;
    fn iter_mut(&mut self) -> Iter<&mut T>;
    fn first(&self) -> Option<&T>;
    fn last(&self) -> Option<&T>;
    fn get(&self, index: usize) -> Option<&T>;
    fn contains(&self, value: &T) -> bool where T: PartialEq;
    fn to_vec(&self) -> Vec<T> where T: Clone;
    fn join(&self, separator: &str) -> String where T: BorrowStr;
    fn concat(&self) -> String where T: BorrowStr;
    fn sort(&mut self) where T: Ord;
    fn sort_unstable(&mut self) where T: Ord;
    fn sort_by(&mut self, compare: FnMut(&T, &T) -> Ordering);
    fn sort_by_key<K>(&mut self, key: FnMut(&T) -> K) where K: Ord;
    fn split_at(&self, middle: usize) -> (&[T], &[T]);
    fn split_first(&self) -> Option<(&T, &[T])>;
    fn swap(&mut self, a: usize, b: usize);
    fn windows(&self, size: usize) -> Iter<&[T]>;
    fn starts_with(&self, needle: &[T]) -> bool where T: PartialEq;
    fn reverse(&mut self);
}
impl str {
    fn len(&self) -> usize;
    fn is_empty(&self) -> bool;
    fn as_bytes(&self) -> &[u8];
    fn bytes(&self) -> Iter<u8>;
    fn chars(&self) -> Iter<char>;
    fn lines(&self) -> Iter<&str>;
    fn split<P>(&self, pattern: P) -> Iter<&str> where P: Pattern;
    fn split_whitespace(&self) -> Iter<&str>;
    fn split_once<P>(&self, delimiter: P) -> Option<(&str, &str)> where P: Pattern;
    fn rsplit_once<P>(&self, delimiter: P) -> Option<(&str, &str)> where P: Pattern;
    fn strip_prefix<P>(&self, prefix: P) -> Option<&str> where P: Pattern;
    fn strip_suffix<P>(&self, suffix: P) -> Option<&str> where P: Pattern;
    fn trim(&self) -> &str;
    fn trim_end(&self) -> &str;
    fn trim_start(&self) -> &str;
    fn trim_matches<P>(&self, pattern: P) -> &str where P: DoublePattern;
    fn trim_end_matches<P>(&self, pattern: P) -> &str where P: Pattern;
    fn trim_start_matches<P>(&self, pattern: P) -> &str where P: Pattern;
    fn contains<P>(&self, pattern: P) -> bool where P: Pattern;
    fn starts_with<P>(&self, pattern: P) -> bool where P: Pattern;
    fn ends_with<P>(&self, pattern: P) -> bool where P: Pattern;
    fn find<P>(&self, pattern: P) -> Option<usize> where P: Pattern;
    fn matches<P>(&self, pattern: P) -> Iter<&str> where P: Pattern;
    fn replace<P>(&self, pattern: P, replacement: &str) -> String where P: Pattern;
    fn replacen<P>(&self, pattern: P, replacement: &str, count: usize) -> String where P: Pattern;
    fn to_lowercase(&self) -> String;
    fn to_uppercase(&self) -> String;
    fn repeat(&self, count: usize) -> String;
    fn parse<F>(&self) -> Result<F, ParseError<F>> where F: FromStr;
}
impl String {
    fn new() -> String;
    fn push_str(&mut self, text: &str);
    fn push(&mut self, character: char);
    fn as_str(&self) -> &str;
    fn into_bytes(self) -> Vec<u8>;
    fn from_utf8(bytes: Vec<u8>) -> Result<String, FromUtf8Error>;
    fn from_utf8_lossy(bytes: &[u8]) -> Cow;
}
impl Cow {
    fn into_owned(self) -> String;
}
impl char {
    fn is_alphanumeric(self) -> bool;
    fn is_whitespace(self) -> bool;
    fn is_ascii_digit(&self) -> bool;
}
impl u8 {
    fn is_ascii_alphanumeric(&self) -> bool;
}
impl u64 {
    fn div_ceil(self, divisor: u64) -> u64;
    fn saturating_add(self, other: u64) -> u64;
    fn saturating_sub(self, other: u64) -> u64;
    fn wrapping_add(self, other: u64) -> u64;
    fn wrapping_mul(self, other: u64) -> u64;
    fn is_multiple_of(self, other: u64) -> bool;
}
impl usize {
    fn div_ceil(self, divisor: usize) -> usize;
    fn saturating_sub(self, other: usize) -> usize;
}
impl NonZeroU64 {
    fn new(value: u64) -> Option<NonZeroU64>;
    fn get(self) -> u64;
}
impl<T> Option<T> {
    fn is_some(&self) -> bool;
    fn is_none(&self) -> bool;
    fn is_some_and(self, predicate: FnOnce(T) -> bool) -> bool;
    fn as_ref(&self) -> Option<&T>;
    fn as_mut(&mut self) -> Option<&mut T>;
    fn as_deref(&self) -> Option<&DerefTarget<T>>;
    fn map<U>(self, transform: FnOnce(T) -> U) -> Option<U>;
    fn map_or<U>(self, default: U, transform: FnOnce(T) -> U) -> U;
    fn and_then<U>(self, transform: FnOnce(T) -> Option<U>) -> Option<U>;
    fn filter(self, predicate: FnOnce(&T) -> bool) -> Option<T>;
    fn unwrap(self) -> T;
    fn expect(self, message: &str) -> T;
    fn unwrap_or(self, default: T) -> T;
    fn unwrap_or_else(self, fallback: FnOnce() -> T) -> T;
    fn unwrap_or_default(self) -> T where T: Default;
    fn ok_or<E>(self, error: E) -> Result<T, E>;
    fn ok_or_else<E>(self, error: FnOnce() -> E) -> Result<T, E>;
    fn or(self, other: Option<T>) -> Option<T>;
    fn iter(&self) -> Iter<&T>;
    fn into_iter(self) -> Iter<T>;
    fn take(&mut self) -> Option<T>;
}
impl<T> Option<&T> {
    fn copied(self) -> Option<T> where T: Copy;
    fn cloned(self) -> Option<T> where T: Clone;
}
impl<T, E> Option<Result<T, E>> {
    fn transpose(self) -> Result<Option<T>, E>;
}
impl<T, E> Result<T, E> {
    fn is_ok(&self) -> bool;
    fn is_err(&self) -> bool;
    fn ok(self) -> Option<T>;
    fn err(self) -> Option<E>;
    fn as_ref(&self) -> Result<&T, &E>;
    fn map<U>(self, transform: FnOnce(T) -> U) -> Result<U, E>;
    fn map_err<F>(self, transform: FnOnce(E) -> F) -> Result<T, F>;
    fn and_then<U>(self, transform: FnOnce(T) -> Result<U, E>) -> Result<U, E>;
    fn unwrap(self) -> T where E: Debug;
    fn expect(self, message: &str) -> T where E: Debug;
    fn unwrap_err(self) -> E where T: Debug;
    fn expect_err(self, message: &str) -> E where T: Debug;
    fn unwrap_or(self, default: T) -> T;
    fn unwrap_or_else(self, fallback: FnOnce(E) -> T) -> T;
    fn unwrap_or_default(self) -> T where T: Default;
}
impl<T> Result<T, SqliteError> {
    fn optional(self) -> Result<Option<T>, SqliteError>;
}
impl<K, V> BTreeMap<K, V> {
    fn new() -> BTreeMap<K, V>;
    fn len(&self) -> usize;
    fn is_empty(&self) -> bool;
    fn insert(&mut self, key: K, value: V) -> Option<V> where K: Ord;
    fn remove<Q>(&mut self, key: &Q) -> Option<V> where K: Borrow<Q>;
    fn get<Q>(&self, key: &Q) -> Option<&V> where K: Borrow<Q>;
    fn get_mut<Q>(&mut self, key: &Q) -> Option<&mut V> where K: Borrow<Q>;
    fn contains_key<Q>(&self, key: &Q) -> bool where K: Borrow<Q>;
    fn entry(&mut self, key: K) -> Entry<K, V> where K: Ord;
    fn keys(&self) -> Iter<&K>;
    fn values(&self) -> Iter<&V>;
    fn into_values(self) -> Iter<V>;
    fn into_keys(self) -> Iter<K>;
    fn iter(&self) -> Iter<(&K, &V)>;
    fn into_iter(self) -> Iter<(K, V)>;
    fn extend<I>(&mut self, values: I) where I: IntoIterator<(K, V)>;
}
impl<K, V> Entry<K, V> {
    fn or_default(self) -> &mut V where V: Default;
    fn or_insert(self, default: V) -> &mut V;
    fn or_insert_with(self, default: FnOnce() -> V) -> &mut V;
}
impl<T> BTreeSet<T> {
    fn new() -> BTreeSet<T>;
    fn len(&self) -> usize;
    fn is_empty(&self) -> bool;
    fn insert(&mut self, value: T) -> bool where T: Ord;
    fn contains<Q>(&self, value: &Q) -> bool where T: Borrow<Q>;
    fn first(&self) -> Option<&T>;
    fn last(&self) -> Option<&T>;
    fn iter(&self) -> Iter<&T>;
    fn into_iter(self) -> Iter<T>;
    fn extend<I>(&mut self, values: I) where I: IntoIterator<T>;
    fn is_subset(&self, other: &BTreeSet<T>) -> bool;
    fn is_disjoint(&self, other: &BTreeSet<T>) -> bool;
}
impl<T> Iter<T> {
    fn next(&mut self) -> Option<T>;
    fn iter(self) -> Iter<T>;
    fn into_iter(self) -> Iter<T>;
    fn map<U>(self, transform: FnMut(T) -> U) -> Iter<U>;
    fn filter(self, predicate: FnMut(&T) -> bool) -> Iter<T>;
    fn filter_map<U>(self, transform: FnMut(T) -> Option<U>) -> Iter<U>;
    fn flat_map<I>(self, transform: FnMut(T) -> I) -> Iter<IterItem<I>>;
    fn flatten(self) -> Iter<IterItem<T>>;
    fn enumerate(self) -> Iter<(usize, T)>;
    fn zip<I>(self, other: I) -> Iter<(T, IterItem<I>)>;
    fn chain<I>(self, other: I) -> Iter<T> where I: IntoIterator<T>;
    fn rev(self) -> Iter<T>;
    fn skip(self, count: usize) -> Iter<T>;
    fn take(self, count: usize) -> Iter<T>;
    fn step_by(self, step: usize) -> Iter<T>;
    fn take_while(self, predicate: FnMut(&T) -> bool) -> Iter<T>;
    fn skip_while(self, predicate: FnMut(&T) -> bool) -> Iter<T>;
    fn collect<B>(self) -> B where B: FromIterator<T>;
    fn sum<S>(self) -> S where S: Sum<T>;
    fn count(self) -> usize;
    fn last(self) -> Option<T>;
    fn nth(&mut self, index: usize) -> Option<T>;
    fn all(&mut self, predicate: FnMut(T) -> bool) -> bool;
    fn any(&mut self, predicate: FnMut(T) -> bool) -> bool;
    fn find(&mut self, predicate: FnMut(&T) -> bool) -> Option<T>;
    fn find_map<U>(&mut self, transform: FnMut(T) -> Option<U>) -> Option<U>;
    fn position(&mut self, predicate: FnMut(T) -> bool) -> Option<usize>;
    fn max(self) -> Option<T> where T: Ord;
    fn min(self) -> Option<T> where T: Ord;
    fn max_by_key<K>(self, key: FnMut(&T) -> K) -> Option<T> where K: Ord;
    fn min_by_key<K>(self, key: FnMut(&T) -> K) -> Option<T> where K: Ord;
    fn fold<B>(self, initial: B, step: FnMut(B, T) -> B) -> B;
    fn for_each(self, action: FnMut(T));
    fn eq<I>(self, other: I) -> bool where I: IntoIteratorEq<T>;
}
impl<T> Iter<&T> {
    fn copied(self) -> Iter<T> where T: Copy;
    fn cloned(self) -> Iter<T> where T: Clone;
}
impl Ordering {
    fn then(self, other: Ordering) -> Ordering;
    fn then_with(self, other: FnOnce() -> Ordering) -> Ordering;
    fn reverse(self) -> Ordering;
}
impl<T> Box<T> {
    fn new(value: T) -> Box<T>;
    fn as_ref(&self) -> &T;
}
impl Path {
    fn new(path: &str) -> &Path;
    fn parent(&self) -> Option<&Path>;
    fn join<P>(&self, path: P) -> PathBuf where P: AsRefPath;
    fn display(&self) -> PathDisplay;
    fn extension(&self) -> Option<&OsStr>;
    fn exists(&self) -> bool;
    fn is_file(&self) -> bool;
    fn to_path_buf(&self) -> PathBuf;
    fn file_name(&self) -> Option<&OsStr>;
}
impl PathBuf {
    fn from<P>(path: P) -> PathBuf where P: AsRefPath;
    fn push<P>(&mut self, path: P) where P: AsRefPath;
}
impl DirEntry {
    fn path(&self) -> PathBuf;
}
impl Duration {
    fn from_secs(seconds: u64) -> Duration;
    fn from_millis(milliseconds: u64) -> Duration;
}
impl ExitCode {
    fn from(code: u8) -> ExitCode;
}
impl ExitStatus {
    fn code(&self) -> Option<i32>;
    fn success(&self) -> bool;
}
impl ProcessCommand {
    fn new<S>(program: S) -> ProcessCommand where S: AsRefOsStr;
    fn arg<S>(&mut self, argument: S) -> &mut ProcessCommand where S: AsRefOsStr;
    fn args<I>(&mut self, arguments: I) -> &mut ProcessCommand where I: IntoIteratorOsStr;
    fn current_dir<P>(&mut self, directory: P) -> &mut ProcessCommand where P: AsRefPath;
    fn output(&mut self) -> Result<ProcessOutput, IoError>;
}
impl TcpListener {
    fn bind(address: &str) -> Result<TcpListener, IoError>;
    fn local_addr(&self) -> Result<SocketAddr, IoError>;
    fn accept(&self) -> Result<(TcpStream, SocketAddr), IoError>;
    fn incoming(&self) -> Iter<Result<TcpStream, IoError>>;
}
impl SocketAddr {
    fn port(&self) -> u16;
}
impl TcpStream {
    fn try_clone(&self) -> Result<TcpStream, IoError>;
    fn write_all(&mut self, bytes: &[u8]) -> Result<(), IoError>;
    fn flush(&mut self) -> Result<(), IoError>;
}
impl<R> BufReader<R> {
    fn new(inner: R) -> BufReader<R>;
    fn read_line(&mut self, line: &mut String) -> Result<usize, IoError>;
    fn read_exact(&mut self, buffer: &mut [u8]) -> Result<(), IoError>;
}
impl<T> JoinHandle<T> {
    fn join(self) -> Result<T, PanicPayload>;
}
impl Sha256 {
    fn digest(bytes: &[u8]) -> DigestOutput;
}
impl DigestOutput {
    fn iter(&self) -> Iter<&u8>;
}
impl JsonValue {
    fn as_str(&self) -> Option<&str>;
    fn as_u64(&self) -> Option<u64>;
    fn as_bool(&self) -> Option<bool>;
    fn as_array(&self) -> Option<&Vec<JsonValue>>;
    fn get(&self, key: &str) -> Option<&JsonValue>;
    fn pointer(&self, path: &str) -> Option<&JsonValue>;
    fn is_null(&self) -> bool;
}
impl Connection {
    fn open<P>(path: P) -> Result<Connection, SqliteError> where P: AsRefPath;
    fn open_in_memory() -> Result<Connection, SqliteError>;
    fn execute_batch(&self, sql: &str) -> Result<(), SqliteError>;
    fn execute<P>(&self, sql: &str, parameters: P) -> Result<usize, SqliteError> where P: SqlParams;
    fn query_row<T, P>(&self, sql: &str, parameters: P, mapper: FnOnce(&Row) -> Result<T, SqliteError>) -> Result<T, SqliteError> where P: SqlParams;
    fn transaction(&mut self) -> Result<Transaction, SqliteError>;
    fn last_insert_rowid(&self) -> i64;
}
impl Transaction {
    fn commit(self) -> Result<(), SqliteError>;
}
impl Row {
    fn get<I, T>(&self, index: I) -> Result<T, SqliteError> where I: RowIndex, T: FromSql;
}
impl Agent {
    fn config_builder() -> AgentConfigBuilder;
    fn get(&self, uri: &str) -> RequestWithoutBody;
    fn post(&self, uri: &str) -> RequestWithBody;
}
impl AgentConfigBuilder {
    fn timeout_global(self, limit: Option<Duration>) -> AgentConfigBuilder;
    fn proxy(self, proxy: Option<Proxy>) -> AgentConfigBuilder;
    fn build(self) -> AgentConfig;
}
impl RequestWithoutBody {
    fn call(self) -> Result<HttpResponse, UreqError>;
}
impl RequestWithBody {
    fn send_json<T>(self, payload: T) -> Result<HttpResponse, UreqError> where T: Serialize;
}
impl HttpResponse {
    fn body_mut(&mut self) -> &mut HttpBody;
}
impl HttpBody {
    fn read_json<T>(&mut self) -> Result<T, UreqError> where T: DeserializeOwned;
}
mod functions {
    fn read_to_string<P>(path: P) -> Result<String, IoError> where P: AsRefPath;
    fn write<P, C>(path: P, contents: C) -> Result<(), IoError> where P: AsRefPath, C: AsRefBytes;
    fn read_dir<P>(path: P) -> Result<Iter<Result<DirEntry, IoError>>, IoError> where P: AsRefPath;
    fn create_dir_all<P>(path: P) -> Result<(), IoError> where P: AsRefPath;
    fn remove_dir_all<P>(path: P) -> Result<(), IoError> where P: AsRefPath;
    fn remove_file<P>(path: P) -> Result<(), IoError> where P: AsRefPath;
    fn from_str<T>(text: &str) -> Result<T, JsonError> where T: DeserializeOwned;
    fn to_string<T>(value: &T) -> Result<String, JsonError> where T: Serialize;
    fn to_string_pretty<T>(value: &T) -> Result<String, JsonError> where T: Serialize;
    fn to_value<T>(value: T) -> Result<JsonValue, JsonError> where T: Serialize;
    fn from_value<T>(value: JsonValue) -> Result<T, JsonError> where T: DeserializeOwned;
    fn spawn<T>(task: FnOnce() -> T) -> JoinHandle<T>;
    fn process_id() -> u32;
}
