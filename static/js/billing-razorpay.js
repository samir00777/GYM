(() => {
  "use strict";
  const form = document.getElementById("pay-form");
  const data = JSON.parse(document.getElementById("razorpay-data").textContent);

  // Posts what Razorpay answered. Without a signature the site asks Razorpay itself.
  const send = (paymentId = "", signature = "") => {
    form.elements.razorpay_payment_id.value = paymentId;
    form.elements.razorpay_signature.value = signature;
    form.submit();
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!window.Razorpay) return gainz.toast("Razorpay did not load. Check your connection and try again.");
    const checkout = new Razorpay({
      ...data,
      handler: (answer) => send(answer.razorpay_payment_id, answer.razorpay_signature),
      // A UPI payment can be done although this window was closed, so always ask.
      modal: { ondismiss: () => send() },
    });
    checkout.open();
  });
})();
