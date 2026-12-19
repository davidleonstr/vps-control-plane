import { toast } from "react-toastify";

/** Run a mutation with pending, success and error toasts. Resolves to true on success. */
export async function runTask(promise, messages) {
  try {
    await toast.promise(promise, {
      pending: messages.pending,
      success: messages.success,
      error: { render: ({ data }) => data.message },
    });
    return true;
  } catch {
    return false;
  }
}
