class PowCaptcha extends HTMLElement {
  connectedCallback() {// runs when the tag appears on the page
    this.innerHTML = `<p role="status" aria-live="polite"></p>`;
    this.result = this.querySelector("p");
    this.form = this.closest("form");

    //we send the form ourselves, so the page doesn't reload
    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.send();
    });
  }

  async send() 
  {
    this.result.textContent = "Sending...";
    const data = JSON.stringify(Object.fromEntries(new FormData(this.form)));
    const headers = { "Content-Type": "application/json" };

    //1st send
    let response = await fetch(this.form.action, { method: "POST", headers: headers, body: data });
    let reply = await response.json();

    if (reply.challenge) 
    {
      this.result.textContent = "Too many requests. Verifying, please wait...";
      const nonce = await this.solve(reply.challenge);
      if (nonce === null) 
      {
        this.result.textContent = "Took too long. Please try again.";
        return;
      }
      headers["X-PoW-Challenge"] = btoa(JSON.stringify(reply.challenge));
      headers["X-PoW-Nonce"] = String(nonce);

      //2nd send
      response = await fetch(this.form.action, { method: "POST", headers: headers, body: data });
      reply = await response.json();
    }

    //show the result
    this.result.textContent = reply.message || "Error: " + (reply.error||response.status);
  }

  //give the puzzle to worker and wait for answer
  solve(challenge) 
  {
    return new Promise((resolve) => {
      const w = new Worker("/static/pow_worker.js");
      w.onmessage = (event) => {
        w.terminate();
        resolve(event.data.expired ? null : event.data.nonce);
      };
      w.postMessage(challenge);//send the puzzle to the worker
    });
  }
}

customElements.define("pow-captcha", PowCaptcha);   //registers the <pow-captcha> tag