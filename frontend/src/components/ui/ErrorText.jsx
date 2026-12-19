export default function ErrorText({ children }) {
  return children ? <p role="alert" className="mb-3 text-rose-500">{children}</p> : null;
}
