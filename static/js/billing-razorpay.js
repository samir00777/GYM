(() => {
  "use strict";
  const form = document.getElementById("pay-form");
  const data = JSON.parse(document.getElementById("razorpay-data").textContent);

  // Posts what Razorpay answered. An empty signature marks the payment as failed.
  const send = (paymentId = "", signature = "") => {
    form.elements.razorpay_payment_id.value = paymentId;
    form.elements.razorpay_signature.value = signature;
    form.submit();
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!window.Razorpay) return gainz.toast("Razorpay did not load. Check your connection and try again.");
    let failed = false;
    const checkout = new Razorpay({
      ...data,
      handler: (answer) => send(answer.razorpay_payment_id, answer.razorpay_signature),
      // Razorpay lets the person retry in its own window, so report a failure on closing.
      modal: { ondismiss: () => { if (failed) send(); } },
    });
    checkout.on("payment.failed", () => { failed = true; });
    checkout.open();
  });
})();
