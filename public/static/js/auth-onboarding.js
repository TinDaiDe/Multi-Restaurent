/* Dedicated Auth, Phone+Password Login, OTP Sandbox & 3-Role KYC Onboarding */
(() => {
  const ROLE_REDIRECT = {
    CUSTOMER: "/",
    RESTAURANT: "/restaurant/orders",
    RESTAURANT_MANAGER: "/restaurant/orders",
    DRIVER: "/driver/order-board",
    ADMIN: "/admin/dashboard",
  };

  const DOC_DEFS_BY_ROLE = {
    DRIVER: [
      {
        doc_type: "CCCD_FRONT",
        label: "CCCD / CMND mặt trước",
        desc: "Ảnh rõ 4 góc, không lóa sáng",
      },
      {
        doc_type: "CCCD_BACK",
        label: "CCCD / CMND mặt sau",
        desc: "Thấy rõ mã QR và ngày cấp",
      },
      {
        doc_type: "DRIVER_LICENSE",
        label: "Giấy phép lái xe (GPLX)",
        desc: "Còn hiệu lực theo loại xe đăng ký",
      },
    ],
    RESTAURANT_MANAGER: [
      {
        doc_type: "BUSINESS_LICENSE",
        label: "Giấy phép kinh doanh",
        desc: "Bản chụp hoặc bản scan PDF GPKD",
      },
      {
        doc_type: "FOOD_SAFETY_CERT",
        label: "Chứng nhận An toàn thực phẩm",
        desc: "Giấy chứng nhận cơ sở đủ điều kiện ATTP",
      },
      {
        doc_type: "STORE_PHOTO",
        label: "Ảnh mặt tiền quán",
        desc: "Thấy rõ bảng hiệu và địa chỉ quán",
      },
    ],
  };
  DOC_DEFS_BY_ROLE.RESTAURANT = DOC_DEFS_BY_ROLE.RESTAURANT_MANAGER;

  const MAX_KYC_BYTES = 5 * 1024 * 1024;
  const ALLOWED_KYC_EXT = new Set([".jpg", ".jpeg", ".png", ".webp", ".pdf"]);

  function saveAuthSession(authData) {
    if (!authData?.access_token) return;
    try {
      localStorage.setItem("labep-token", authData.access_token);
      if (authData.refresh_token) {
        localStorage.setItem("labep-refresh-token", authData.refresh_token);
      }
      if (authData.user) {
        localStorage.setItem("labep-user", JSON.stringify(authData.user));
      }
      sessionStorage.removeItem("labep_pending_auth");
    } catch {
      // Ignore storage quota / private mode failures
    }
  }

  function extractDetailMessage(detail, fallback) {
    if (typeof detail === "string" && detail.trim()) return detail;
    if (detail && typeof detail === "object") {
      if (typeof detail.message === "string" && detail.message.trim()) {
        return detail.message;
      }
      if (Array.isArray(detail) && detail.length > 0) {
        return detail.map((item) => item.msg || String(item)).join("; ");
      }
    }
    return fallback;
  }

  async function apiRequest(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (options.token) {
      headers.set("Authorization", `Bearer ${options.token}`);
    }
    let body = options.body;
    if (body && !(body instanceof FormData) && typeof body !== "string") {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(body);
    }
    const resp = await fetch(url, {
      method: options.method || (body ? "POST" : "GET"),
      headers,
      body,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const err = new Error(
        extractDetailMessage(data.detail, "Yêu cầu không thành công."),
      );
      err.status = resp.status;
      err.detail = data.detail;
      throw err;
    }
    return data;
  }

  function toastMessage(msg) {
    if (window.View?.toast) {
      window.View.toast(msg);
    }
  }

  function showAlert(kind, message) {
    const box = document.getElementById("pageAuthAlert");
    if (!box) return;
    box.className = "auth-alert";
    if (!kind || !message) {
      box.classList.add("hidden");
      box.textContent = "";
      return;
    }
    box.classList.add(`auth-alert--${kind}`);
    box.textContent = message;
    box.classList.remove("hidden");
  }

  function setStepBadges(activeStep, doneSteps = []) {
    const doneSet = new Set(doneSteps);
    document.querySelectorAll("[data-step-badge]").forEach((el) => {
      const stepNum = Number(el.dataset.stepBadge);
      el.classList.toggle("is-active", stepNum === activeStep);
      el.classList.toggle("is-done", doneSet.has(stepNum));
    });
  }

  function showSandboxHint(otpInfo) {
    if (!otpInfo?.sandbox_mode) return;
    const codeText = otpInfo.sandbox_otp
      ? `Mã OTP thử nghiệm (Sandbox): ${otpInfo.sandbox_otp} (hoặc nhập 123456).`
      : "Chế độ Sandbox: có thể nhập mã 123456 để thử nghiệm.";
    toastMessage(codeText);
    showAlert("pending", codeText);
  }

  function wireOtpGroup(groupName) {
    const container = document.querySelector(`[data-otp-group="${groupName}"]`);
    if (!container) return;
    const inputs = Array.from(container.querySelectorAll("input.otp-digit"));
    inputs.forEach((input, idx) => {
      input.addEventListener("input", () => {
        const clean = input.value.replace(/\D/g, "");
        if (clean.length > 1) {
          clean
            .slice(0, inputs.length - idx)
            .split("")
            .forEach((digit, offset) => {
              inputs[idx + offset].value = digit;
            });
          const nextIdx = Math.min(inputs.length - 1, idx + clean.length);
          inputs[nextIdx].focus();
          return;
        }
        input.value = clean;
        if (clean && idx < inputs.length - 1) {
          inputs[idx + 1].focus();
        }
      });

      input.addEventListener("keydown", (event) => {
        if (event.key === "Backspace" && !input.value && idx > 0) {
          inputs[idx - 1].value = "";
          inputs[idx - 1].focus();
        }
      });

      input.addEventListener("paste", (event) => {
        const pasted = (event.clipboardData?.getData("text") || "")
          .replace(/\D/g, "")
          .slice(0, inputs.length);
        if (!pasted) return;
        event.preventDefault();
        inputs.forEach((box, boxIdx) => {
          box.value = pasted[boxIdx] || "";
        });
        const focusIdx = Math.min(inputs.length - 1, Math.max(0, pasted.length - 1));
        inputs[focusIdx].focus();
      });
    });
  }

  function readOtpGroup(groupName) {
    const container = document.querySelector(`[data-otp-group="${groupName}"]`);
    if (!container) return "";
    return Array.from(container.querySelectorAll("input.otp-digit"))
      .map((el) => el.value.trim())
      .join("");
  }

  function clearOtpGroup(groupName) {
    const container = document.querySelector(`[data-otp-group="${groupName}"]`);
    if (!container) return;
    container.querySelectorAll("input.otp-digit").forEach((el) => {
      el.value = "";
    });
  }

  function validateKycFile(file) {
    if (!file) return "Vui lòng chọn tệp giấy tờ.";
    const dotIdx = file.name.lastIndexOf(".");
    const ext = dotIdx >= 0 ? file.name.slice(dotIdx).toLowerCase() : "";
    if (!ALLOWED_KYC_EXT.has(ext)) {
      return "Chỉ chấp nhận tệp ảnh .jpg, .jpeg, .png, .webp hoặc tài liệu .pdf.";
    }
    if (file.size <= 0) {
      return "Tệp được chọn đang rỗng.";
    }
    if (file.size > MAX_KYC_BYTES) {
      return "Dung lượng mỗi tệp tối đa 5 MB.";
    }
    return null;
  }

  function renderKycSlots({
    container,
    role,
    token,
    existingDocs = [],
    onStatusChange,
  }) {
    const defs = DOC_DEFS_BY_ROLE[role] || DOC_DEFS_BY_ROLE.DRIVER;
    const docsByType = {};
    existingDocs.forEach((doc) => {
      docsByType[doc.doc_type] = doc;
    });
    const localPreviews = {};

    const draw = () => {
      container.innerHTML = "";
      defs.forEach((def) => {
        const existing = docsByType[def.doc_type];
        const previewInfo = localPreviews[def.doc_type];
        const isUploaded = Boolean(
          existing && existing.review_status !== "REJECTED",
        );

        const card = document.createElement("div");
        card.className = `kyc-upload-card${isUploaded ? " is-uploaded" : ""}`;
        card.dataset.docType = def.doc_type;

        const meta = document.createElement("div");
        meta.className = "kyc-upload-meta";

        const title = document.createElement("b");
        title.textContent = def.label;
        meta.appendChild(title);

        const desc = document.createElement("span");
        if (existing) {
          if (existing.review_status === "REJECTED") {
            desc.textContent = `Cần tải lại${existing.reject_reason ? `: ${existing.reject_reason}` : ""}`;
            desc.style.color = "#b42318";
          } else if (existing.review_status === "APPROVED") {
            desc.textContent = "Đã duyệt — đạt yêu cầu";
            desc.style.color = "#146345";
          } else {
            const nameText = previewInfo?.name || existing.file_path;
            desc.textContent = `Đã tải lên (${nameText})`;
            desc.style.color = "#146345";
          }
        } else {
          desc.textContent = def.desc;
        }
        meta.appendChild(desc);
        card.appendChild(meta);

        const controls = document.createElement("div");
        controls.className = "kyc-upload-preview";

        if (previewInfo?.imageUrl) {
          const thumb = document.createElement("img");
          thumb.src = previewInfo.imageUrl;
          thumb.alt = def.label;
          controls.appendChild(thumb);
        } else if (existing?.mime_type === "application/pdf") {
          const badge = document.createElement("span");
          badge.className = "app-badge app-badge--cooking";
          badge.textContent = "PDF";
          controls.appendChild(badge);
        }

        const fileInput = document.createElement("input");
        fileInput.type = "file";
        fileInput.accept = ".jpg,.jpeg,.png,.webp,.pdf";
        fileInput.hidden = true;

        const pickBtn = document.createElement("button");
        pickBtn.type = "button";
        pickBtn.className = "auth-secondary-btn";
        pickBtn.textContent = existing ? "Đổi tệp" : "Chọn tệp";
        pickBtn.addEventListener("click", () => fileInput.click());

        fileInput.addEventListener("change", async () => {
          const file = fileInput.files?.[0];
          if (!file) return;
          const validationErr = validateKycFile(file);
          if (validationErr) {
            showAlert("error", validationErr);
            fileInput.value = "";
            return;
          }
          pickBtn.disabled = true;
          pickBtn.textContent = "Đang tải…";
          showAlert(null, "");
          try {
            const fd = new FormData();
            fd.append("doc_type", def.doc_type);
            fd.append("file", file);
            const uploadedDoc = await apiRequest("/api/v1/auth/kyc/upload", {
              method: "POST",
              token,
              body: fd,
            });
            docsByType[def.doc_type] = uploadedDoc;
            if (previewInfo?.imageUrl) {
              URL.revokeObjectURL(previewInfo.imageUrl);
            }
            localPreviews[def.doc_type] = {
              name: file.name,
              imageUrl: file.type.startsWith("image/")
                ? URL.createObjectURL(file)
                : null,
            };
            toastMessage(`Đã tải lên ${def.label}.`);
            draw();
            onStatusChange?.(docsByType);
          } catch (err) {
            showAlert("error", err.message);
            pickBtn.disabled = false;
            pickBtn.textContent = existing ? "Đổi tệp" : "Chọn tệp";
          }
        });

        controls.appendChild(fileInput);
        controls.appendChild(pickBtn);
        card.appendChild(controls);
        container.appendChild(card);
      });
    };

    draw();
  }

  function initLoginPage() {
    const form = document.getElementById("pageLoginForm");
    const phoneInput = document.getElementById("pageLoginPhone");
    const passInput = document.getElementById("pageLoginPassword");
    const otpBox = document.getElementById("loginOtpBox");
    const otpPhoneEl = document.getElementById("loginOtpPhone");
    const verifyOtpBtn = document.getElementById("loginVerifyOtpBtn");
    const resendOtpBtn = document.getElementById("loginResendOtpBtn");
    const resubmitBox = document.getElementById("loginResubmitBox");
    const resubmitSlots = document.getElementById("loginResubmitSlots");
    const resubmitBtn = document.getElementById("loginResubmitBtn");

    wireOtpGroup("login");

    let activePhone = "";
    let kycToken = "";

    document.querySelectorAll("[data-demo-fill]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (phoneInput) phoneInput.value = btn.dataset.demoFill || "";
        if (passInput) passInput.value = btn.dataset.demoPass || "";
        showAlert(null, "");
      });
    });

    async function openKycFlow(token, roleHint) {
      kycToken = token;
      otpBox?.classList.add("hidden");
      resubmitBox?.classList.remove("hidden");
      const info = await apiRequest("/api/v1/auth/kyc/documents", { token });
      const resolvedRole = roleHint || info.user?.role || "DRIVER";
      renderKycSlots({
        container: resubmitSlots,
        role: resolvedRole,
        token,
        existingDocs: info.documents || [],
      });
    }

    async function openOtpFlow(phone, triggerSend) {
      activePhone = phone;
      resubmitBox?.classList.add("hidden");
      otpBox?.classList.remove("hidden");
      if (otpPhoneEl) otpPhoneEl.textContent = phone;
      clearOtpGroup("login");
      if (triggerSend) {
        const otpInfo = await apiRequest("/api/v1/auth/send-otp", {
          body: { phone_number: phone, purpose: "REGISTER" },
        });
        showSandboxHint(otpInfo);
      }
    }

    // Resume pending auth if redirected from login modal
    const params = new URLSearchParams(window.location.search);
    const paramPhone = params.get("phone");
    const paramStep = params.get("step");
    if (paramPhone && phoneInput) {
      phoneInput.value = paramPhone;
    }
    try {
      const pendingRaw = sessionStorage.getItem("labep_pending_auth");
      if (pendingRaw) {
        const pending = JSON.parse(pendingRaw);
        if (paramStep === "otp" && (pending.phone_number || paramPhone)) {
          showAlert("pending", pending.message || "Tài khoản chưa xác thực OTP.");
          openOtpFlow(pending.phone_number || paramPhone, true).catch(() => {});
        } else if (paramStep === "resubmit" && pending.resubmit_token) {
          showAlert("error", pending.message || "Hồ sơ đối tác bị từ chối.");
          openKycFlow(pending.resubmit_token, pending.role).catch(() => {});
        }
      }
    } catch {
      // ignore invalid session payload
    }

    form?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const phone = phoneInput.value.trim();
      const password = passInput.value;
      const submitBtn = form.querySelector('button[type="submit"]');
      submitBtn.disabled = true;
      showAlert(null, "");
      otpBox?.classList.add("hidden");
      resubmitBox?.classList.add("hidden");

      try {
        const data = await apiRequest("/api/v1/auth/login", {
          body: { phone_number: phone, username: phone, password },
        });
        saveAuthSession(data);
        showAlert("success", "Đăng nhập thành công! Đang chuyển hướng…");
        const target = ROLE_REDIRECT[data.user?.role] || "/";
        window.location.replace(target);
      } catch (err) {
        const detail = err.detail;
        if (err.status === 403 && detail && typeof detail === "object") {
          if (detail.next_action === "VERIFY_OTP" || detail.account_status === "UNVERIFIED") {
            showAlert("pending", detail.message || err.message);
            await openOtpFlow(detail.phone_number || phone, true).catch((e) => {
              showAlert("error", e.message);
            });
          } else if (detail.account_status === "PENDING_APPROVAL") {
            showAlert("pending", detail.message || err.message);
          } else if (detail.account_status === "REJECTED") {
            showAlert("error", detail.message || err.message);
            if (detail.resubmit_token) {
              await openKycFlow(detail.resubmit_token, detail.role).catch((e) => {
                showAlert("error", e.message);
              });
            }
          } else {
            showAlert("error", err.message);
          }
        } else {
          showAlert("error", err.message);
        }
      } finally {
        submitBtn.disabled = false;
      }
    });

    verifyOtpBtn?.addEventListener("click", async () => {
      const code = readOtpGroup("login");
      if (code.length < 6) {
        showAlert("error", "Vui lòng nhập đủ 6 chữ số OTP.");
        return;
      }
      verifyOtpBtn.disabled = true;
      try {
        const res = await apiRequest("/api/v1/auth/verify-otp", {
          body: {
            phone_number: activePhone,
            otp_code: code,
            purpose: "REGISTER",
          },
        });
        if (res.next_step === "KYC_UPLOAD" && res.onboarding_token) {
          showAlert("success", "Đã xác thực số điện thoại. Vui lòng hoàn tất tải giấy tờ KYC.");
          await openKycFlow(res.onboarding_token, res.user?.role);
        } else if (res.access_token) {
          saveAuthSession(res);
          showAlert("success", "Xác thực thành công! Đang chuyển hướng…");
          window.location.replace(ROLE_REDIRECT[res.user?.role] || "/");
        } else {
          showAlert("success", res.message || "Xác thực thành công.");
        }
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        verifyOtpBtn.disabled = false;
      }
    });

    resendOtpBtn?.addEventListener("click", async () => {
      if (!activePhone) return;
      resendOtpBtn.disabled = true;
      try {
        const otpInfo = await apiRequest("/api/v1/auth/send-otp", {
          body: { phone_number: activePhone, purpose: "REGISTER" },
        });
        showSandboxHint(otpInfo);
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        resendOtpBtn.disabled = false;
      }
    });

    resubmitBtn?.addEventListener("click", async () => {
      if (!kycToken) return;
      resubmitBtn.disabled = true;
      try {
        const res = await apiRequest("/api/v1/auth/kyc/submit", {
          method: "POST",
          token: kycToken,
        });
        resubmitBox?.classList.add("hidden");
        try {
          sessionStorage.removeItem("labep_pending_auth");
        } catch {}
        showAlert(
          "pending",
          res.message || "Đã gửi lại hồ sơ thành công. Vui lòng chờ quản trị viên phê duyệt.",
        );
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        resubmitBtn.disabled = false;
      }
    });
  }

  function initForgotPasswordPage() {
    const phoneForm = document.getElementById("forgotPhoneForm");
    const phoneInput = document.getElementById("forgotPhoneInput");
    const otpSection = document.getElementById("forgotOtpSection");
    const phoneLabel = document.getElementById("forgotPhoneLabel");
    const verifyBtn = document.getElementById("forgotVerifyBtn");
    const resendBtn = document.getElementById("forgotResendBtn");
    const resetForm = document.getElementById("forgotResetForm");

    wireOtpGroup("forgot");

    let activePhone = "";
    let resetToken = "";

    phoneForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const phone = phoneInput.value.trim();
      const submitBtn = phoneForm.querySelector('button[type="submit"]');
      submitBtn.disabled = true;
      showAlert(null, "");
      try {
        const otpInfo = await apiRequest("/api/v1/auth/send-otp", {
          body: { phone_number: phone, purpose: "RESET_PASSWORD" },
        });
        activePhone = phone;
        if (phoneLabel) phoneLabel.textContent = phone;
        otpSection?.classList.remove("hidden");
        clearOtpGroup("forgot");
        showSandboxHint(otpInfo);
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        submitBtn.disabled = false;
      }
    });

    resendBtn?.addEventListener("click", async () => {
      if (!activePhone) return;
      resendBtn.disabled = true;
      try {
        const otpInfo = await apiRequest("/api/v1/auth/send-otp", {
          body: { phone_number: activePhone, purpose: "RESET_PASSWORD" },
        });
        showSandboxHint(otpInfo);
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        resendBtn.disabled = false;
      }
    });

    verifyBtn?.addEventListener("click", async () => {
      const code = readOtpGroup("forgot");
      if (code.length < 6) {
        showAlert("error", "Vui lòng nhập đủ 6 chữ số OTP.");
        return;
      }
      verifyBtn.disabled = true;
      showAlert(null, "");
      try {
        const res = await apiRequest("/api/v1/auth/verify-otp", {
          body: {
            phone_number: activePhone,
            otp_code: code,
            purpose: "RESET_PASSWORD",
          },
        });
        resetToken = res.reset_token;
        phoneForm?.classList.add("hidden");
        otpSection?.classList.add("hidden");
        resetForm?.classList.remove("hidden");
        setStepBadges(2, [1]);
        showAlert("success", "Đã xác nhận số điện thoại. Vui lòng nhập mật khẩu mới.");
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        verifyBtn.disabled = false;
      }
    });

    resetForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const newPassword = document.getElementById("forgotNewPass").value;
      const confirmPassword = document.getElementById("forgotConfirmPass").value;
      if (newPassword !== confirmPassword) {
        showAlert("error", "Mật khẩu xác nhận không khớp.");
        return;
      }
      const submitBtn = resetForm.querySelector('button[type="submit"]');
      submitBtn.disabled = true;
      try {
        const res = await apiRequest("/api/v1/auth/forgot-password/reset", {
          body: {
            reset_token: resetToken,
            new_password: newPassword,
            confirm_password: confirmPassword,
          },
        });
        setStepBadges(0, [1, 2]);
        resetForm.classList.add("hidden");
        showAlert(
          "success",
          res.message || "Đặt lại mật khẩu thành công. Bạn có thể đăng nhập ngay bây giờ.",
        );
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        submitBtn.disabled = false;
      }
    });

    pwdForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const curPass = document.getElementById("secPwdCurrent")?.value || "";
      const newPass = document.getElementById("secPwdNew")?.value || "";
      const confirmPass = document.getElementById("secPwdConfirm")?.value || "";
      if (newPass.length < 8) {
        showAlert("error", "Mật khẩu mới phải có ít nhất 8 ký tự.");
        return;
      }
      if (newPass !== confirmPass) {
        showAlert("error", "Xác nhận mật khẩu mới chưa khớp.");
        return;
      }
      const activeToken = localStorage.getItem("labep-token") || "";
      const submitBtn = document.getElementById("secPwdSubmitBtn");
      submitBtn.disabled = true;
      showAlert(null, "");
      try {
        const res = await apiRequest("/api/v1/auth/change-password", {
          method: "POST",
          token: activeToken,
          body: {
            current_password: curPass,
            new_password: newPass,
          },
        });
        if (res?.access_token) saveAuthSession(res);
        pwdForm.reset();
        showAlert(
          "success",
          res?.message || "Đã đổi mật khẩu thành công.",
        );
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        submitBtn.disabled = false;
      }
    });
  }

  function initCustomerRegisterPage() {
    const form = document.getElementById("regCustomerForm");
    const otpStep = document.getElementById("custOtpStep");
    const otpPhoneEl = document.getElementById("custOtpPhone");
    const verifyBtn = document.getElementById("custVerifyBtn");
    const resendBtn = document.getElementById("custResendBtn");

    wireOtpGroup("customer");
    let registeredPhone = "";

    form?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fd = new FormData(form);
      const payload = {
        full_name: String(fd.get("full_name") || "").trim(),
        phone_number: String(fd.get("phone_number") || "").trim(),
        email: String(fd.get("email") || "").trim() || null,
        password: String(fd.get("password") || ""),
        confirm_password: String(fd.get("confirm_password") || ""),
      };
      if (payload.password !== payload.confirm_password) {
        showAlert("error", "Mật khẩu xác nhận không khớp.");
        return;
      }
      const submitBtn = form.querySelector('button[type="submit"]');
      submitBtn.disabled = true;
      showAlert(null, "");
      try {
        const res = await apiRequest("/api/v1/auth/register/customer", {
          body: payload,
        });
        registeredPhone = res.user?.phone || payload.phone_number;
        if (otpPhoneEl) otpPhoneEl.textContent = registeredPhone;
        form.classList.add("hidden");
        otpStep?.classList.remove("hidden");
        clearOtpGroup("customer");
        showSandboxHint(res.otp);
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        submitBtn.disabled = false;
      }
    });

    resendBtn?.addEventListener("click", async () => {
      if (!registeredPhone) return;
      resendBtn.disabled = true;
      try {
        const otpInfo = await apiRequest("/api/v1/auth/send-otp", {
          body: { phone_number: registeredPhone, purpose: "REGISTER" },
        });
        showSandboxHint(otpInfo);
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        resendBtn.disabled = false;
      }
    });

    verifyBtn?.addEventListener("click", async () => {
      const code = readOtpGroup("customer");
      if (code.length < 6) {
        showAlert("error", "Vui lòng nhập đủ 6 chữ số OTP.");
        return;
      }
      verifyBtn.disabled = true;
      showAlert(null, "");
      try {
        const res = await apiRequest("/api/v1/auth/verify-otp", {
          body: {
            phone_number: registeredPhone,
            otp_code: code,
            purpose: "REGISTER",
          },
        });
        saveAuthSession(res);
        showAlert("success", "Kích hoạt tài khoản thành công! Đang chuyển về trang chủ…");
        window.location.replace(ROLE_REDIRECT[res.user?.role] || "/");
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        verifyBtn.disabled = false;
      }
    });
  }

  function initPartnerRegisterPage(roleKey) {
    const isDriver = roleKey === "DRIVER";
    const form = document.getElementById(
      isDriver ? "regDriverForm" : "regRestaurantForm",
    );
    const otpStep = document.getElementById(isDriver ? "drvOtpStep" : "restOtpStep");
    const otpPhoneEl = document.getElementById(
      isDriver ? "drvOtpPhone" : "restOtpPhone",
    );
    const verifyBtn = document.getElementById(
      isDriver ? "drvVerifyBtn" : "restVerifyBtn",
    );
    const resendBtn = document.getElementById(
      isDriver ? "drvResendBtn" : "restResendBtn",
    );
    const kycStep = document.getElementById(isDriver ? "drvKycStep" : "restKycStep");
    const kycSlots = document.getElementById(
      isDriver ? "drvKycSlots" : "restKycSlots",
    );
    const kycSubmitBtn = document.getElementById(
      isDriver ? "drvKycSubmitBtn" : "restKycSubmitBtn",
    );
    const doneStep = document.getElementById(
      isDriver ? "drvDoneStep" : "restDoneStep",
    );
    const otpGroup = isDriver ? "driver" : "restaurant";

    wireOtpGroup(otpGroup);

    let registeredPhone = "";
    let onboardingToken = "";

    if (!isDriver && form) {
      const pickerHost = document.getElementById("restLocationPicker");
      if (pickerHost && window.App?.LocationPicker) {
        new window.App.LocationPicker(pickerHost, {
          address: form.elements.restaurant_address,
          latitude: form.elements.latitude,
          longitude: form.elements.longitude,
          center: { latitude: 10.778921, longitude: 106.691405 },
        });
      }
    }

    form?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fd = new FormData(form);
      const password = String(fd.get("password") || "");
      const confirmPassword = String(fd.get("confirm_password") || "");
      if (password !== confirmPassword) {
        showAlert("error", "Mật khẩu xác nhận không khớp.");
        return;
      }

      const rawLat = String(fd.get("latitude") || "").trim();
      const rawLng = String(fd.get("longitude") || "").trim();
      const payload = isDriver
        ? {
            full_name: String(fd.get("full_name") || "").trim(),
            phone_number: String(fd.get("phone_number") || "").trim(),
            email: String(fd.get("email") || "").trim() || null,
            vehicle_type: String(fd.get("vehicle_type") || "MOTORBIKE"),
            license_plate: String(fd.get("license_plate") || "").trim(),
            password,
            confirm_password: confirmPassword,
          }
        : {
            full_name: String(fd.get("full_name") || "").trim(),
            restaurant_name: String(fd.get("restaurant_name") || "").trim(),
            restaurant_address: String(fd.get("restaurant_address") || "").trim(),
            phone_number: String(fd.get("phone_number") || "").trim(),
            email: String(fd.get("email") || "").trim() || null,
            opening_time: String(fd.get("opening_time") || "07:00"),
            closing_time: String(fd.get("closing_time") || "21:30"),
            latitude: rawLat ? Number(rawLat) : null,
            longitude: rawLng ? Number(rawLng) : null,
            password,
            confirm_password: confirmPassword,
          };

      const submitBtn = form.querySelector('button[type="submit"]');
      submitBtn.disabled = true;
      showAlert(null, "");
      try {
        const endpoint = isDriver
          ? "/api/v1/auth/register/driver"
          : "/api/v1/auth/register/restaurant";
        const res = await apiRequest(endpoint, { body: payload });
        registeredPhone = res.user?.phone || payload.phone_number;
        if (otpPhoneEl) otpPhoneEl.textContent = registeredPhone;
        form.classList.add("hidden");
        otpStep?.classList.remove("hidden");
        clearOtpGroup(otpGroup);
        showSandboxHint(res.otp);
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        submitBtn.disabled = false;
      }
    });

    resendBtn?.addEventListener("click", async () => {
      if (!registeredPhone) return;
      resendBtn.disabled = true;
      try {
        const otpInfo = await apiRequest("/api/v1/auth/send-otp", {
          body: { phone_number: registeredPhone, purpose: "REGISTER" },
        });
        showSandboxHint(otpInfo);
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        resendBtn.disabled = false;
      }
    });

    verifyBtn?.addEventListener("click", async () => {
      const code = readOtpGroup(otpGroup);
      if (code.length < 6) {
        showAlert("error", "Vui lòng nhập đủ 6 chữ số OTP.");
        return;
      }
      verifyBtn.disabled = true;
      showAlert(null, "");
      try {
        const res = await apiRequest("/api/v1/auth/verify-otp", {
          body: {
            phone_number: registeredPhone,
            otp_code: code,
            purpose: "REGISTER",
          },
        });
        onboardingToken = res.onboarding_token;
        setStepBadges(2, [1]);
        otpStep?.classList.add("hidden");
        kycStep?.classList.remove("hidden");
        renderKycSlots({
          container: kycSlots,
          role: roleKey,
          token: onboardingToken,
          existingDocs: [],
        });
        showAlert(
          "success",
          "Xác thực SĐT thành công! Vui lòng tải lên đầy đủ giấy tờ KYC bên dưới.",
        );
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        verifyBtn.disabled = false;
      }
    });

    kycSubmitBtn?.addEventListener("click", async () => {
      if (!onboardingToken) return;
      kycSubmitBtn.disabled = true;
      showAlert(null, "");
      try {
        await apiRequest("/api/v1/auth/kyc/submit", {
          method: "POST",
          token: onboardingToken,
        });
        setStepBadges(0, [1, 2]);
        kycStep?.classList.add("hidden");
        doneStep?.classList.remove("hidden");
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        kycSubmitBtn.disabled = false;
      }
    });
  }

  function initSecurityPage() {
    const form = document.getElementById("securityPhoneForm");
    const pwdForm = document.getElementById("securityPasswordForm");
    const notice = document.getElementById("secLoginNotice");
    const infoEl = document.getElementById("secCurrentUserInfo");
    const newPhoneInput = document.getElementById("secNewPhone");
    const currentPassInput = document.getElementById("secCurrentPass");
    const sendOtpBtn = document.getElementById("secSendOtpBtn");
    const otpStep = document.getElementById("secOtpStep");
    const otpPhoneEl = document.getElementById("secOtpPhone");

    wireOtpGroup("security");

    const token = localStorage.getItem("labep-token") || "";
    if (!token) {
      form?.classList.add("hidden");
      pwdForm?.classList.add("hidden");
      notice?.classList.remove("hidden");
      return;
    }

    try {
      const user = JSON.parse(localStorage.getItem("labep-user") || "null");
      if (user && infoEl) {
        infoEl.textContent = `Tài khoản: ${user.full_name || ""} · SĐT hiện tại: ${user.phone || "Chưa có"}`;
      }
    } catch {
      // Ignore parse failure
    }

    let pendingPhone = "";

    newPhoneInput?.addEventListener("input", () => {
      if (pendingPhone && newPhoneInput.value.trim() !== pendingPhone) {
        otpStep?.classList.add("hidden");
        clearOtpGroup("security");
      }
    });

    sendOtpBtn?.addEventListener("click", async () => {
      const phone = newPhoneInput.value.trim();
      if (!phone) {
        showAlert("error", "Vui lòng nhập số điện thoại mới trước khi gửi OTP.");
        return;
      }
      sendOtpBtn.disabled = true;
      showAlert(null, "");
      try {
        const otpInfo = await apiRequest("/api/v1/auth/send-otp", {
          body: { phone_number: phone, purpose: "CHANGE_PHONE" },
        });
        pendingPhone = otpInfo.phone_number || phone;
        if (otpPhoneEl) otpPhoneEl.textContent = pendingPhone;
        otpStep?.classList.remove("hidden");
        clearOtpGroup("security");
        showSandboxHint(otpInfo);
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        sendOtpBtn.disabled = false;
      }
    });

    form?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const otpCode = readOtpGroup("security");
      if (otpCode.length < 6) {
        showAlert("error", "Vui lòng nhập đủ 6 chữ số OTP.");
        return;
      }
      const activeToken = localStorage.getItem("labep-token") || "";
      const submitBtn = document.getElementById("secSubmitBtn");
      submitBtn.disabled = true;
      showAlert(null, "");
      try {
        const res = await apiRequest("/api/v1/auth/change-phone", {
          method: "POST",
          token: activeToken,
          body: {
            current_password: currentPassInput.value,
            new_phone_number: newPhoneInput.value.trim(),
            otp_code: otpCode,
          },
        });
        saveAuthSession(res);
        if (infoEl && res.user) {
          infoEl.textContent = `Tài khoản: ${res.user.full_name || ""} · SĐT hiện tại: ${res.user.phone || ""}`;
        }
        otpStep?.classList.add("hidden");
        form.reset();
        clearOtpGroup("security");
        showAlert(
          "success",
          res.message || "Đã cập nhật số điện thoại mới thành công.",
        );
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        submitBtn.disabled = false;
      }
    });

    pwdForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const curPass = document.getElementById("secPwdCurrent")?.value || "";
      const newPass = document.getElementById("secPwdNew")?.value || "";
      const confirmPass = document.getElementById("secPwdConfirm")?.value || "";
      if (newPass.length < 8) {
        showAlert("error", "Mật khẩu mới phải có ít nhất 8 ký tự.");
        return;
      }
      if (newPass !== confirmPass) {
        showAlert("error", "Xác nhận mật khẩu mới chưa khớp.");
        return;
      }
      const activeToken = localStorage.getItem("labep-token") || "";
      const submitBtn = document.getElementById("secPwdSubmitBtn");
      submitBtn.disabled = true;
      showAlert(null, "");
      try {
        const res = await apiRequest("/api/v1/auth/change-password", {
          method: "POST",
          token: activeToken,
          body: {
            current_password: curPass,
            new_password: newPass,
          },
        });
        if (res?.access_token) saveAuthSession(res);
        pwdForm.reset();
        showAlert(
          "success",
          res?.message || "Đã đổi mật khẩu thành công.",
        );
      } catch (err) {
        showAlert("error", err.message);
      } finally {
        submitBtn.disabled = false;
      }
    });
  }

  const GUEST_ONLY_PAGES = new Set([
    "login",
    "forgot-password",
    "register-customer",
    "register-driver",
    "register-restaurant",
  ]);

  function readActiveSessionUser() {
    try {
      const token = localStorage.getItem("labep-token") || "";
      const userRaw = localStorage.getItem("labep-user") || "";
      if (!token || !userRaw) return null;
      const parts = token.split(".");
      const encoded = parts.length === 3 ? parts[1] : parts[0];
      if (!encoded) return null;
      const pad = "=".repeat((4 - (encoded.length % 4)) % 4);
      const payload = JSON.parse(
        atob(encoded.replace(/-/g, "+").replace(/_/g, "/") + pad),
      );
      if (
        !payload ||
        typeof payload.exp !== "number" ||
        payload.exp * 1000 <= Date.now()
      ) {
        return null;
      }
      const user = JSON.parse(userRaw);
      if (!user || !user.role || user.status !== "ACTIVE") return null;
      return user;
    } catch {
      return null;
    }
  }

  function enforceGuestOnly(pageType) {
    if (!GUEST_ONLY_PAGES.has(pageType)) return false;
    const activeUser = readActiveSessionUser();
    if (!activeUser) return false;
    window.location.replace(ROLE_REDIRECT[activeUser.role] || "/");
    return true;
  }

  function wirePasswordToggles() {
    const eyeOpenSvg =
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
    const eyeClosedSvg =
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.94 17.94A10.9 10.9 0 0 1 12 19c-7 0-11-7-11-7a21.8 21.8 0 0 1 5.06-5.94M9.9 4.24A9.1 9.1 0 0 1 12 4c7 0 11 7 11 7a21.8 21.8 0 0 1-2.16 3.19"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';
    document.querySelectorAll('.auth-card input[type="password"]').forEach((inp) => {
      if (inp.closest(".auth-pass-wrap")) return;
      const wrap = document.createElement("div");
      wrap.className = "auth-pass-wrap";
      inp.parentNode.insertBefore(wrap, inp);
      wrap.appendChild(inp);

      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "auth-pass-toggle";
      toggle.setAttribute("aria-label", "Hiện mật khẩu");
      toggle.innerHTML = eyeOpenSvg;
      toggle.addEventListener("click", () => {
        const showing = inp.type === "text";
        inp.type = showing ? "password" : "text";
        toggle.innerHTML = showing ? eyeOpenSvg : eyeClosedSvg;
        toggle.setAttribute(
          "aria-label",
          showing ? "Hiện mật khẩu" : "Ẩn mật khẩu",
        );
      });
      wrap.appendChild(toggle);
    });
  }

  function enhanceAuthShell() {
    const asideCopy = document.querySelector(".auth-aside-copy");
    if (asideCopy && !asideCopy.querySelector(".auth-aside-stats")) {
      const stats = document.createElement("div");
      stats.className = "auth-aside-stats";
      stats.innerHTML = `
        <div><strong>50+</strong><span>Món ngon chuẩn vị</span></div>
        <div><strong>~25 phút</strong><span>Giao nhanh nội thành</span></div>
        <div><strong>4.9 ★</strong><span>Thanh toán Tiền mặt &amp; Ví</span></div>
      `;
      asideCopy.appendChild(stats);
    }

    const cardHead = document.querySelector(".auth-card-head");
    if (cardHead && !cardHead.querySelector(".auth-card-topbar")) {
      const bar = document.createElement("div");
      bar.className = "auth-card-topbar";
      bar.innerHTML =
        '<a class="auth-back-home" href="/">← Về trang chủ Lá Bếp</a>';
      cardHead.insertBefore(bar, cardHead.firstChild);
    }
  }

  window.addEventListener("pageshow", () => {
    const pageEl = document.querySelector("[data-auth-page]");
    if (pageEl) enforceGuestOnly(pageEl.dataset.authPage);
  });

  document.addEventListener("DOMContentLoaded", () => {
    const pageEl = document.querySelector("[data-auth-page]");
    if (!pageEl) return;
    const pageType = pageEl.dataset.authPage;
    if (enforceGuestOnly(pageType)) return;
    enhanceAuthShell();
    wirePasswordToggles();
    if (pageType === "login") initLoginPage();
    else if (pageType === "forgot-password") initForgotPasswordPage();
    else if (pageType === "register-customer") initCustomerRegisterPage();
    else if (pageType === "register-driver") initPartnerRegisterPage("DRIVER");
    else if (pageType === "register-restaurant") {
      initPartnerRegisterPage("RESTAURANT_MANAGER");
    } else if (pageType === "account-security") {
      initSecurityPage();
    }
  });
})();
